"""The Music window: Steady's own tracks (or your file) under the whole video, sound effects at the playhead, and
Cut to the beat. Everything here is one Undo step each."""
import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import i18n
from . import music as MU
from .dots import DotHeading
from .widgets import Tabs, TickSlider, Toggle

t = i18n.t


class MusicSheet(QDialog):
    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t("Music"))
        self.setObjectName("root")
        self.setModal(True)
        self.resize(720, 600)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 22, 28, 20)
        v.setSpacing(10)
        v.addWidget(DotHeading("Music", cell=3.2))
        sub = QLabel(t("Steady's own music and sounds: free to use anywhere, even in paid work. Or bring your own."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.tabs = Tabs(["Music", "Sound effects"])
        v.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._music_page())
        self.stack.addWidget(self._sfx_page())
        v.addWidget(self.stack, 1)
        self.tabs.changed.connect(self.stack.setCurrentIndex)
        nav = QHBoxLayout()
        self.note = QLabel("")
        self.note.setObjectName("faint")
        nav.addWidget(self.note, 1)
        done = QPushButton(t("Done"))
        done.setObjectName("primary")
        done.setMinimumWidth(110)
        done.clicked.connect(self.accept)
        nav.addWidget(done)
        v.addLayout(nav)
        self._sync()

    # ------------------------------------------------------------ helpers
    def _player(self):
        from .audio_studio import Player
        if not hasattr(self, "_pl"):
            self._pl = Player()
        return self._pl

    def _listen(self, path):
        """Play a few seconds of a track or effect (decoded in the background the first time)."""
        pl = self._player()
        if not pl.ok:
            self.note.setText(t("No sound output on this computer."))
            return

        def work():
            try:
                b = MU.buffer(path)
                pl.play(b[: 44100 * 12], 0)
            except Exception:                              # noqa
                pass
        threading.Thread(target=work, daemon=True).start()

    def done(self, r):
        if hasattr(self, "_pl"):
            self._pl.stop()
        super().done(r)

    def _project_changed(self):
        self.w.tlw.update()
        self._sync()

    # ------------------------------------------------------------ music
    def _music_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        self.list = QListWidget()
        self.list.setMinimumHeight(190)
        for key, name, mood, path in MU.library("music"):
            it = QListWidgetItem(f"{t(name)}    ·    {t(mood)}")
            it.setData(Qt.UserRole, path)
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        b_l = QPushButton(t("Listen"))
        b_l.clicked.connect(lambda: self._listen(self.list.currentItem().data(Qt.UserRole)) if self.list.currentItem() else None)
        b_s = QPushButton(t("Stop"))
        b_s.clicked.connect(lambda: self._player().stop())
        b_own = QPushButton(t("Your own file..."))
        b_own.clicked.connect(self._own)
        b_use = QPushButton(t("Use this music"))
        b_use.setObjectName("primary")
        b_use.clicked.connect(lambda: self._use(self.list.currentItem().data(Qt.UserRole)) if self.list.currentItem() else None)
        for b in (b_l, b_s):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_own)
        row.addWidget(b_use)
        lay.addLayout(row)
        self.cur = QLabel()
        self.cur.setObjectName("cap")
        lay.addWidget(self.cur)
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.addWidget(QLabel(t("Music volume")), 0, 0)
        self.vol = TickSlider(0, 150, 70)
        self.vol.valueChanged.connect(lambda v: self._set("vol", int(v)))
        g.addWidget(self.vol, 0, 1)
        g.addWidget(QLabel(t("Lower the music when someone speaks")), 1, 0)
        self.duck = Toggle(True)
        self.duck.toggled.connect(lambda on: self._set("duck", bool(on)))
        g.addWidget(self.duck, 1, 1, Qt.AlignLeft)
        g.addWidget(QLabel(t("Fade out at the end")), 2, 0)
        self.fade = Toggle(True)
        self.fade.toggled.connect(lambda on: self._set("fade", bool(on)))
        g.addWidget(self.fade, 2, 1, Qt.AlignLeft)
        lay.addLayout(g)
        row = QHBoxLayout()
        self.b_beat = QPushButton(t("Cut my clips to the beat"))
        self.b_beat.clicked.connect(self._beat)
        self.b_rm = QPushButton(t("Remove music"))
        self.b_rm.clicked.connect(self._remove)
        row.addWidget(self.b_beat)
        row.addStretch(1)
        row.addWidget(self.b_rm)
        lay.addLayout(row)
        return page

    def _sync(self):
        m = MU.settings(self.w.project)
        self.cur.setText(t("Playing under your video") + ": " + (MU.name_of(m["path"]) if m else t("No music")))
        for wd in (self.vol, self.duck, self.fade, self.b_rm):
            wd.setEnabled(bool(m))
        self.b_beat.setEnabled(bool(m) and len(self.w.project.clusters) >= 2)
        if m:
            self.vol.setValue(int(m["vol"]), emit=False)
            self.duck.setChecked(bool(m["duck"]))
            self.fade.setChecked(bool(m["fade"]))
        if hasattr(self, "sfx_list"):
            self.sfx_list.clear()
            for s in self.w.project.sounds:
                it = QListWidgetItem(f"{MU.name_of(s['path'])}    {s['t']:.1f} s")
                self.sfx_list.addItem(it)

    def _use(self, path):
        if not path:
            return
        self.w.push_undo()
        self.w.project.music = dict(MU.DEFAULT, **dict(getattr(self.w.project, "music", {}) or {}), path=path)
        threading.Thread(target=lambda: MU.buffer(path), daemon=True).start()     # ready for the first play
        self.w.say(t("Music") + ": " + MU.name_of(path))
        self._project_changed()

    def _own(self):
        p, _ = QFileDialog.getOpenFileName(self, t("Choose music"), "", "Audio (*.mp3 *.m4a *.wav *.aac *.flac *.ogg)")
        if p:
            self._use(p)

    def _set(self, k, v):
        if not getattr(self.w.project, "music", None):
            return
        self.w.project.music[k] = v

    def _remove(self):
        self.w.push_undo()
        self.w.project.music = {}
        self._project_changed()

    def _beat(self):
        m = MU.settings(self.w.project)
        if not m:
            return
        self.w.push_undo()
        n = MU.beat_cut(self.w.project, MU.beat_times(m["path"]))
        self.w.set_project(self.w.project)
        self.note.setText(t("Cuts moved to the beat") + f": {n}")
        self._project_changed()

    # ------------------------------------------------------------ sound effects
    def _sfx_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self._faint("Click to hear it. Add puts it where the playhead is."))
        g = QGridLayout()
        g.setSpacing(8)
        self._sfx_pick = None
        self.sfx_btns = []
        for n, (key, name, _m, path) in enumerate(MU.library("sfx")):
            b = QPushButton(t(name))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, p=path, bb=b: self._sfx_choose(p, bb))
            g.addWidget(b, n // 4, n % 4)
            self.sfx_btns.append(b)
        lay.addLayout(g)
        row = QHBoxLayout()
        row.addStretch(1)
        add = QPushButton(t("Add at the playhead"))
        add.setObjectName("primary")
        add.clicked.connect(self._sfx_add)
        row.addWidget(add)
        lay.addLayout(row)
        lay.addWidget(self._faint("In this video"))
        self.sfx_list = QListWidget()
        lay.addWidget(self.sfx_list, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        rm = QPushButton(t("Remove"))
        rm.clicked.connect(self._sfx_remove)
        row.addWidget(rm)
        lay.addLayout(row)
        return page

    @staticmethod
    def _faint(text):
        lb = QLabel(t(text))
        lb.setObjectName("faint")
        lb.setWordWrap(True)
        return lb

    def _sfx_choose(self, path, btn):
        self._sfx_pick = path
        for b in self.sfx_btns:
            b.setChecked(b is btn)
        self._listen(path)

    def _sfx_add(self):
        if not self._sfx_pick:
            return
        w = self.w
        now = w.cl.start + w.tl.value() / w.st.fps if w.ready() else 0.0
        w.push_undo()
        w.project.sounds.append(dict(path=self._sfx_pick, t=round(now, 3), vol=100))
        w.project.sounds.sort(key=lambda s: s["t"])
        self._project_changed()

    def _sfx_remove(self):
        r = self.sfx_list.currentRow()
        if 0 <= r < len(self.w.project.sounds):
            self.w.push_undo()
            self.w.project.sounds.pop(r)
            self._project_changed()
