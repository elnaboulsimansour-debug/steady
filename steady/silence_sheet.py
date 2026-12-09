"""Remove silences: pick how much to cut, see how many seconds that removes, then cut (one Undo step)."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import i18n
from . import silence as SI
from .dots import DotHeading
from .widgets import TickSlider

t = i18n.t


class SilenceSheet(QDialog):
    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t("Remove silences"))
        self.setObjectName("root")
        self.setModal(True)
        self.resize(460, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)
        v.addWidget(DotHeading("Silences", cell=3.0))
        sub = QLabel(t("Cuts the quiet gaps between what people say, in every clip. Steady keeps a little air so no word is clipped."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        g = QGridLayout()
        g.setVerticalSpacing(8)
        self.amount = TickSlider(0, 100, 50, height=34)
        self.gap = TickSlider(3, 30, 6, ticks=27, major=3, height=34)          # tenths of a second
        self.pad = TickSlider(0, 40, 12, ticks=40, major=10, height=34)        # hundredths
        for r, (lb, wd) in enumerate((("How much to cut", self.amount), ("Shortest gap to cut", self.gap),
                                      ("Air kept around words", self.pad))):
            q = QLabel(t(lb))
            q.setObjectName("muted")
            g.addWidget(q, r, 0)
            g.addWidget(wd, r, 1)
        v.addLayout(g)
        self.res = QLabel(t("Reading the sound..."))
        self.res.setWordWrap(True)
        v.addWidget(self.res)
        v.addStretch()
        nav = QHBoxLayout()
        nav.addStretch()
        cancel = QPushButton(t("Cancel"))
        cancel.clicked.connect(self.reject)
        nav.addWidget(cancel)
        self.go = QPushButton(t("Cut the silences"))
        self.go.setObjectName("primary")
        self.go.setEnabled(False)
        self.go.clicked.connect(self._cut)
        nav.addWidget(self.go)
        v.addLayout(nav)
        self.cache = getattr(w, "_silence_cache", None)
        if self.cache is None:
            self.cache = w._silence_cache = {}
        self.spans = {}
        self._due = QTimer(self, singleShot=True, interval=120)
        self._due.timeout.connect(self._count)
        for s in (self.amount, self.gap, self.pad):
            s.valueChanged.connect(lambda _v: self._due.start())
        QTimer.singleShot(0, self._read)

    def _read(self):
        proj = self.w.project
        need = [c.take.path for c in proj.clusters if c.take.path not in self.cache]
        if not need:
            self._count()
            return

        def job(pr, cancel):
            SI.plan(proj, self.cache, cancel=cancel, progress=pr)
        self.w.start("export", job, t("Reading the sound"), then=self._count)

    def _count(self):
        if not all(c.take.path in self.cache for c in self.w.project.clusters):
            return
        self.spans = SI.plan(self.w.project, self.cache, self.amount.value(), self.gap.value() / 10, self.pad.value() / 100)
        lo_hi = {}
        for c in self.w.project.clusters:
            lo_hi.setdefault(c.take.path, []).append((c.take.in_s, c.take.in_s + c.length))
        total, n = 0.0, 0
        for p, sp in self.spans.items():
            for a, b in sp:
                for lo, hi in lo_hi.get(p, []):
                    o = min(b, hi) - max(a, lo)
                    if o > 0.05:
                        total += o
                        n += 1
        if n == 0:
            self.res.setText(t("No quiet gaps found with these settings."))
            self.go.setEnabled(False)
        else:
            self.res.setText(t("{n} gaps, {s} seconds will be cut.").replace("{n}", str(n)).replace("{s}", f"{total:.1f}"))
            self.go.setEnabled(True)

    def _cut(self):
        w = self.w
        w.push_undo()
        gone = SI.apply(w.project, self.spans)
        w.set_project(w.project)
        w.say(t("SILENCES CUT") + f" -{gone:.1f}S")
        self.accept()
