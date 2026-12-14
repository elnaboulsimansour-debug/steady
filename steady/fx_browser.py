"""The Effects panel (Beta 1.0 (2)), like Edits / CapCut: preview tiles of your own shot to add effects, and the
effects you added as layers you can reorder, hide, duplicate, delete and open (EDIT) for every setting - Area,
person / background, timing and keyframes on video.

Shared by the video Effects page (grade_panel.py) and the photo Effects tab (photo_panel.py). The panel never owns
the layers: a host gives it

    get_layers() -> list          the clip's or photo's layers (fx_layers.py dicts)
    set_layers(layers)            store them (and re-render)
    frame() -> BGR or None        a small copy of the picture for the tiles
    time_now() -> seconds         playhead from the clip start (video)
    duration() -> seconds/None    clip length (video)
    show_handle(h or None)        draw (cx, cy, rx, ry, shape) on the picture, draggable
    person_ready() -> bool        is the person cut-out there?
    find_person()                 make it (asks for the one-time download if needed)
"""
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

import cv2
import numpy as np

from . import fx_layers as FL
from . import fx_pro as PRO
from . import i18n
from . import icons
from . import theme as T
from .dots import DotLabel
from .fx_ui import FxSettings, KeyButton
from .widgets import Segmented, TickSlider, row_label

TILE_W, TILE_H = 112, 63
COLS = 3


def _label(key):
    from . import fx as FX
    return FX.LABELS.get(key, key)


PHOTO_SKIP = ("grain", "grain_size")        # photos have their own grain under Classic


def _skip(key, vid, photo):
    return key == "grain_size" or (photo and (vid or key in PHOTO_SKIP))


def _groups(photo):
    from . import fx as FX
    out = []
    for k, _l, g, vid, _h in FX.EFFECTS:
        if _skip(k, vid, photo):
            continue
        if g not in out:
            out.append(g)
    return out


def _pix(bgr):
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    q = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(q)


def _ibtn(name, tip, checkable=False):
    b = QToolButton()
    b.setIcon(icons.icon(name, T.MUTED, 16))
    b.setIconSize(QSize(16, 16))
    b.setAutoRaise(True)
    b.setCheckable(checkable)
    b.setFixedSize(26, 26)
    b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class FxPanel(QWidget):
    def __init__(self, host, photo=False):
        super().__init__()
        self.host, self.photo = host, photo
        self.rows = []
        self.tiles = {}
        self._open = None                 # (layer id) whose settings box is open
        self._frame_sig = None
        self._todo = []
        self._t = 0.0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        head = QHBoxLayout()
        cap = QLabel("YOUR EFFECTS")
        cap.setObjectName("cap")
        cap.setFont(T.mono(9, True, 2))
        self.count = QLabel("")
        self.count.setStyleSheet(f"color:{T.MUTED};")
        clear = QPushButton("CLEAR ALL")
        clear.setToolTip("Remove every effect from this photo." if photo else "Remove every effect from this clip.")
        clear.clicked.connect(self.clear)
        head.addWidget(cap)
        head.addWidget(self.count)
        head.addStretch(1)
        head.addWidget(clear)
        v.addLayout(head)
        self.empty = QLabel("No effects yet. Tap one below to add it - add as many as you like, then press EDIT "
                            "to set it up.")
        self.empty.setObjectName("hint")
        self.empty.setWordWrap(True)
        v.addWidget(self.empty)
        self.list_w = QWidget()
        self.list_v = QVBoxLayout(self.list_w)
        self.list_v.setContentsMargins(0, 0, 0, 0)
        self.list_v.setSpacing(6)
        v.addWidget(self.list_w)

        cap2 = QLabel("ADD AN EFFECT")
        cap2.setObjectName("cap")
        cap2.setFont(T.mono(9, True, 2))
        v.addSpacing(6)
        v.addWidget(cap2)
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.t("Search effects"))
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)
        self.groups = ["All"] + _groups(photo)
        self.cats = Segmented(self.groups, 0, rows=3)
        self.cats.changed.connect(lambda _i: self._filter())
        v.addWidget(self.cats)
        self.grid_w = QWidget()
        self.grid = QGridLayout(self.grid_w)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        v.addWidget(self.grid_w)
        from . import fx as FX
        for key, label, grp, vid, tip in FX.EFFECTS:
            if _skip(key, vid, photo):
                continue
            b = QToolButton()
            b.setObjectName("styleTile")
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(TILE_W, TILE_H))
            b.setFixedSize(TILE_W + 10, TILE_H + 30)
            b.setFont(T.mono(8, True, 0.6))
            b.setText(i18n.t(label))
            b.setToolTip(i18n.t(tip))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.add(k))
            self.tiles[key] = (b, grp, label)
        self._filter()
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_some)
        self._clock = QTimer(self)
        self._clock.setInterval(250)
        self._clock.timeout.connect(self._tick)
        if not photo:
            self._clock.start()

    # ------------------------------------------------------------------ tiles
    def _filter(self):
        q = self.search.text().strip().lower()
        g = self.groups[self.cats.index()]
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().hide()
        n = 0
        for key, (b, grp, label) in self.tiles.items():
            show = (g == "All" or grp == g) and (not q or q in label.lower() or q in i18n.t(label).lower()
                                                 or q in key or q in i18n.t(grp).lower())
            if show:
                self.grid.addWidget(b, n // COLS, n % COLS)
                b.show()
                n += 1

    def refresh_tiles(self, force=False):
        f = self.host.frame()
        if f is None:
            return
        h, w = f.shape[:2]
        s = max(TILE_W / w, TILE_H / h)
        small = cv2.resize(f, (max(TILE_W, int(w * s + 0.5)), max(TILE_H, int(h * s + 0.5))), interpolation=cv2.INTER_AREA)
        oy, ox = (small.shape[0] - TILE_H) // 2, (small.shape[1] - TILE_W) // 2
        small = np.ascontiguousarray(small[oy:oy + TILE_H, ox:ox + TILE_W])
        sig = cv2.resize(small, (12, 7), interpolation=cv2.INTER_AREA).tobytes()
        if sig == self._frame_sig and not force:
            return
        self._frame_sig, self._small = sig, small
        self._todo = list(self.tiles)
        self._timer.start()

    def _render_some(self):
        from . import fx as FX
        for _ in range(4):
            if not self._todo:
                self._timer.stop()
                return
            key = self._todo.pop(0)
            try:
                d = {key: 80.0}
                img = FX.apply_stack(self._small, d, 3, 30.0)
            except Exception:
                img = self._small
            self.tiles[key][0].setIcon(_pix(img))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(60, self.refresh_tiles)

    # ------------------------------------------------------------------ layers
    def layers(self):
        return FL.clean(self.host.get_layers())

    def _store(self, layers, rebuild=False):
        self.host.set_layers(layers)
        if rebuild:
            self.reload()

    def add(self, key):
        L = FL.new_layer(key, 70.0 if key != "grain" else 45.0)
        if not self.photo:
            t = self.host.time_now() or 0.0
            dur = self.host.duration()
            if dur and t > 0.05 and t < dur - 0.3:       # like Edits: the effect starts at the playhead
                L["t0"] = round(t, 2)
        layers = self.layers() + [L]
        self._open = L["id"]
        self._store(layers, rebuild=True)

    def clear(self):
        self._open = None
        self.host.show_handle(None)
        self._store([], rebuild=True)

    def reload(self):
        layers = self.layers()
        for r in self.rows:
            r.setParent(None)
            r.deleteLater()
        self.rows = []
        for n, L in enumerate(layers):
            r = LayerRow(self, L, n, len(layers))
            self.list_v.addWidget(r)
            self.rows.append(r)
        self.empty.setVisible(not layers)
        self.count.setText(str(len(layers)) if layers else "")
        if self._open and not any(L["id"] == self._open for L in layers):
            self._open = None
        if self._open is None:
            self.host.show_handle(None)
        for r in self.rows:
            if r.L["id"] == self._open:
                r.edit.setChecked(True)

    def _mutate(self, lid, fn, rebuild=False):
        layers = self.layers()
        for i, L in enumerate(layers):
            if L["id"] == lid:
                fn(layers, i, L)
                break
        self._store(layers, rebuild)
        return layers

    def move(self, lid, d):
        def fn(layers, i, L):
            j = max(0, min(len(layers) - 1, i + d))
            layers.insert(j, layers.pop(i))
        self._mutate(lid, fn, rebuild=True)

    def duplicate(self, lid):
        def fn(layers, i, L):
            layers.insert(i + 1, FL.copy_layer(L))
        self._mutate(lid, fn, rebuild=True)

    def delete(self, lid):
        if self._open == lid:
            self._open = None
        self._mutate(lid, lambda layers, i, L: layers.pop(i), rebuild=True)

    def set_open(self, lid, on):
        if on:
            self._open = lid
            for r in self.rows:
                if r.L["id"] != lid and r.edit.isChecked():
                    r.edit.blockSignals(True)
                    r.edit.setChecked(False)
                    r.edit.blockSignals(False)
                    r.close_box()
        elif self._open == lid:
            self._open = None
            self.host.show_handle(None)

    def open_row(self):
        for r in self.rows:
            if r.L["id"] == self._open and r.box is not None:
                return r
        return None

    def route_moved(self, cx, cy):
        r = self.open_row()
        if r is None or r.box is None or r.box.fx.handle() is None:
            return False
        r.box.fx.moved(cx, cy)
        return True

    def _tick(self):
        if not self.isVisible():
            return
        t = self.host.time_now()
        if t is None or abs(t - self._t) < 0.01:
            return
        self._t = t
        r = self.open_row()
        if r is not None:
            r.refresh_values()


class LayerRow(QFrame):
    def __init__(self, panel, L, n, total):
        super().__init__()
        self.panel, self.L, self.box = panel, L, None
        self.setObjectName("card")
        self.setStyleSheet(f"QFrame#card {{ border:1px solid {T.LINE}; border-radius:8px; background:{T.PANEL2}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(2)
        up = _ibtn("chevron-up", i18n.t("Move up (applied earlier)"))
        dn = _ibtn("chevron-down", i18n.t("Move down (applied later)"))
        up.setEnabled(n > 0)
        dn.setEnabled(n < total - 1)
        up.clicked.connect(lambda: panel.move(L["id"], -1))
        dn.clicked.connect(lambda: panel.move(L["id"], 1))
        eye = _ibtn("eye" if L.get("on", True) else "eye-off", i18n.t("Show or hide this effect"), True)
        eye.setChecked(not L.get("on", True))
        eye.clicked.connect(self._toggle_on)
        name = QLabel(i18n.t(_label(L["key"])))
        name.setFont(T.mono(9, True, 1.2))
        if not L.get("on", True):
            name.setStyleSheet(f"color:{T.FAINT};")
        dup = _ibtn("copy", i18n.t("Duplicate this effect"))
        dup.clicked.connect(lambda: panel.duplicate(L["id"]))
        rm = _ibtn("trash-2", i18n.t("Delete this effect"))
        rm.clicked.connect(lambda: panel.delete(L["id"]))
        self.edit = QPushButton("EDIT")
        self.edit.setCheckable(True)
        self.edit.setFixedWidth(52)
        self.edit.setFont(T.mono(8, True, 1.2))
        self.edit.setToolTip(i18n.t("Open this effect's settings: position, size, angle, colour, speed and where it shows."))
        self.edit.toggled.connect(self._edit)
        for w in (up, dn, eye):
            top.addWidget(w)
        top.addSpacing(4)
        top.addWidget(name, 1)
        for w in (dup, rm, self.edit):
            top.addWidget(w)
        v.addLayout(top)

        line = QHBoxLayout()
        self.sl = TickSlider(0, 100, int(round(FL.value(L, "amount", panel._t))), ticks=0, major=0, height=20)
        self.sl.setToolTip(i18n.t("Strength"))
        self.val = DotLabel(str(self.sl.value()), cell=2.0, min_chars=4)
        self.val.live = str(self.sl.value())
        self.sl.valueChanged.connect(self._amount)
        line.addWidget(self.sl, 1)
        line.addWidget(self.val)
        self.kd = None
        if not panel.photo:
            self.kd = KeyButton()
            self.kd.setChecked(FL.key_at(L, "amount", panel._t))
            self.kd.clicked.connect(lambda: self._key("amount"))
            line.addWidget(self.kd)
        v.addLayout(line)
        self.info = QLabel(self._summary())
        self.info.setStyleSheet(f"color:{T.MUTED}; font-size:11px;")
        self.info.setVisible(bool(self.info.text()))
        v.addWidget(self.info)
        self.holder = QVBoxLayout()
        self.holder.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.holder)

    def _summary(self):
        L, bits = self.L, []
        if not self.panel.photo:
            t0, t1 = float(L.get("t0") or 0), L.get("t1")
            if t0 > 0 or t1 is not None:
                bits.append(f"{t0:.1f} s - " + (f"{float(t1):.1f} s" if t1 is not None else i18n.t("end")))
            if L.get("kf"):
                bits.append(i18n.t("Keyframes"))
        tg = int(L.get("target") or 0)
        if tg:
            bits.append(i18n.t(FL.TARGETS[tg]))
        if (L.get("p") or {}).get("area"):
            bits.append(i18n.t("Area"))
        return "  ·  ".join(bits)

    # ------------------------------------------------------------------ edits
    def _update(self, fn, rebuild=False):
        fn(self.L)
        layers = self.panel.layers()
        for i, L in enumerate(layers):
            if L["id"] == self.L["id"]:
                layers[i] = self.L
        self.panel._store(layers, rebuild)
        self.info.setText(self._summary())
        self.info.setVisible(bool(self.info.text()))

    def _toggle_on(self):
        self._update(lambda L: L.__setitem__("on", not L.get("on", True)), rebuild=True)

    def _amount(self, v):
        self.val.setText(str(int(v)))
        t = self.panel._t
        if (self.L.get("kf") or {}).get("amount"):
            self._update(lambda L: FL.set_key(L, "amount", t, float(v)))
            if self.kd is not None:
                self.kd.setChecked(True)
        else:
            self._update(lambda L: L.__setitem__("amount", float(v)))

    def _key(self, name):
        t = self.panel._t
        if FL.key_at(self.L, name, t):
            self._update(lambda L: FL.drop_key(L, name, t))
        else:
            v = FL.value(self.L, name, t)
            self._update(lambda L: FL.set_key(L, name, t, v))
        self.refresh_values()

    def _edit(self, on):
        self.panel.set_open(self.L["id"], on)
        if on and self.box is None:
            self.box = LayerBox(self)
            self.holder.addWidget(self.box)
        if self.box is not None:
            self.box.setVisible(on)
        if on:
            self.panel.host.show_handle(self.box.fx.handle())

    def close_box(self):
        if self.box is not None:
            self.box.setVisible(False)

    def refresh_values(self):
        t = self.panel._t
        self.sl.setValue(int(round(FL.value(self.L, "amount", t))), emit=False)
        self.val.setText(str(self.sl.value()))
        if self.kd is not None:
            self.kd.setChecked(FL.key_at(self.L, "amount", t))
        if self.box is not None:
            self.box.fx.load()


class LayerBox(QWidget):
    """Under a layer when EDIT is on: the effect's own settings and Area (fx_ui.FxSettings), then who it applies to,
    then (video) when it plays."""

    def __init__(self, row):
        super().__init__()
        self.row = row
        panel = row.panel
        L = row.L
        key = L["key"]
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(6)

        def get():
            t = panel._t
            return {f"{key}.{s[0]}": FL.value(row.L, s[0], t) for s in PRO.schema(key)}

        def put(name, val):
            t = panel._t
            if (row.L.get("kf") or {}).get(name):
                row._update(lambda LL: FL.set_key(LL, name, t, float(val)))
            else:
                row._update(lambda LL: LL.setdefault("p", {}).__setitem__(name, float(val)))

        def reset():
            def fn(LL):
                LL["p"] = {}
                LL["kf"] = {k: v for k, v in (LL.get("kf") or {}).items() if k == "amount"}
            row._update(fn)

        kf = None if panel.photo else ((lambda n: FL.key_at(row.L, n, panel._t)), row._key)
        self.fx = FxSettings(key, get, put, reset, lambda _k, h: panel.host.show_handle(h), kf=kf)
        v.addWidget(self.fx)

        g = QGridLayout()
        g.setHorizontalSpacing(9)
        g.setVerticalSpacing(6)
        g.setContentsMargins(14, 0, 0, 0)
        r = 0
        lab = row_label("Apply to", T.mono(8, True, 1.2), 84, 130)
        lab.setToolTip(i18n.t("Put the effect on everything, only on the person, or only on the background."))
        self.target = Segmented(FL.TARGETS, int(L.get("target") or 0), rows=2)
        self.target.changed.connect(self._target)
        g.addWidget(lab, r, 0)
        g.addWidget(self.target, r, 1, 1, 2)
        r += 1
        self.person = QPushButton("FIND THE PERSON")
        self.person.setToolTip(i18n.t("Find the person in every frame (the same cut-out the Background tool uses)."))
        self.person.clicked.connect(lambda: panel.host.find_person())
        g.addWidget(self.person, r, 1, 1, 2)
        r += 1
        self.times = {}
        if not panel.photo:
            dur = panel.host.duration() or 10.0
            self.dur = dur
            for name, label, hi, tip in (
                    ("t0", "Start", dur, "When the effect starts, from the start of the clip."),
                    ("t1", "End", dur, "When it stops. All the way right = the end of the clip."),
                    ("fin", "Fade in", 3.0, "How long it takes to come in."),
                    ("fout", "Fade out", 3.0, "How long it takes to go away.")):
                lab = row_label(label, T.mono(8, True, 1.2), 84, 130)
                lab.setToolTip(i18n.t(tip))
                sl = TickSlider(0, int(round(hi * 10)), 0, ticks=0, major=0, height=20)
                sl.setToolTip(i18n.t(tip))
                val = DotLabel("0.0", cell=2.0, min_chars=4)
                val.live = "0.0"
                sl.valueChanged.connect(lambda x, n=name: self._time(n, x))
                g.addWidget(lab, r, 0)
                g.addWidget(sl, r, 1)
                g.addWidget(val, r, 2)
                self.times[name] = (sl, val)
                r += 1
            here = QHBoxLayout()
            b0 = QPushButton("START HERE")
            b0.setToolTip(i18n.t("Start the effect at the playhead."))
            b0.clicked.connect(lambda: self._here("t0"))
            b1 = QPushButton("END HERE")
            b1.setToolTip(i18n.t("End the effect at the playhead."))
            b1.clicked.connect(lambda: self._here("t1"))
            here.addWidget(b0)
            here.addWidget(b1)
            here.addStretch(1)
            g.addLayout(here, r, 1, 1, 2)
            r += 1
        g.setColumnStretch(1, 1)
        v.addLayout(g)
        self.load_extra()

    def load_extra(self):
        L = self.row.L
        tg = int(L.get("target") or 0)
        ready = self.row.panel.host.person_ready()
        self.person.setVisible(tg != 0 and not ready)
        for name, (sl, val) in self.times.items():
            x = L.get(name)
            if name == "t1" and x is None:
                x = self.dur
            x = float(x or 0.0)
            sl.setValue(int(round(x * 10)), emit=False)
            val.setText(f"{x:.1f}")

    def _target(self, i):
        self.row._update(lambda L: L.__setitem__("target", int(i)))
        self.load_extra()
        if i and not self.row.panel.host.person_ready():
            self.row.panel.host.find_person()

    def _time(self, name, x):
        sec = x / 10.0
        self.times[name][1].setText(f"{sec:.1f}")
        if name == "t1" and sec >= self.dur - 0.05:
            sec = None
        self.row._update(lambda L: L.__setitem__(name, sec))

    def _here(self, name):
        t = round(self.row.panel.host.time_now() or 0.0, 2)
        self.row._update(lambda L: L.__setitem__(name, t))
        self.load_extra()
