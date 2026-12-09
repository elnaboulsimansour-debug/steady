"""The export queue (Max): edits kept with their export settings, run one after another (overnight, for example)."""
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from . import i18n
from .dots import DotHeading

t = i18n.t
STATE = {"waiting": "Waiting", "running": "Exporting", "done": "Done", "failed": "Failed", "cancelled": "Cancelled"}


class QueueSheet(QDialog):
    def __init__(self, w):
        super().__init__(w)
        from .widgets import pop_in
        pop_in(self)
        self.w = w
        self.setWindowTitle(t("Export queue"))
        self.setObjectName("root")
        self.setModal(False)
        self.resize(620, 460)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(10)
        v.addWidget(DotHeading("Queue", cell=3.0))
        sub = QLabel(t("In Export, Add to queue keeps the edit as it is now with its settings. Start runs them one "
                       "after another; you can close this window."))
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(sub)
        self.list = QListWidget()
        v.addWidget(self.list, 1)
        nav = QHBoxLayout()
        self.rm = QPushButton(t("Remove"))
        self.rm.clicked.connect(self._remove)
        self.clear = QPushButton(t("Clear finished"))
        self.clear.clicked.connect(self._clear)
        nav.addWidget(self.rm)
        nav.addWidget(self.clear)
        nav.addStretch(1)
        self.go = QPushButton(t("Start"))
        self.go.setObjectName("primary")
        self.go.setMinimumWidth(110)
        self.go.clicked.connect(self._start)
        close = QPushButton(t("Close"))
        close.clicked.connect(self.accept)
        nav.addWidget(close)
        nav.addWidget(self.go)
        v.addLayout(nav)
        self.tick = QTimer(self, interval=700)
        self.tick.timeout.connect(self._fill)
        self.tick.start()
        self._fill()

    def q(self):
        return getattr(self.w, "export_queue", None) or []

    def _fill(self):
        cur = self.list.currentRow()
        self.list.clear()
        for j in self.q():
            it = QListWidgetItem(f"{t(STATE.get(j['state'], j['state']))}    {j['name']}    ->  {os.path.basename(j['out'])}")
            self.list.addItem(it)
        if not self.q():
            it = QListWidgetItem(t("The queue is empty. In Export, choose Add to queue."))
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
        if 0 <= cur < self.list.count():
            self.list.setCurrentRow(cur)
        waiting = any(j["state"] == "waiting" for j in self.q())
        running = any(j["state"] == "running" for j in self.q())
        self.go.setEnabled(waiting and not running and not self.w.busy)
        self.clear.setEnabled(any(j["state"] in ("done", "failed", "cancelled") for j in self.q()))

    def _remove(self):
        i = self.list.currentRow()
        q = self.q()
        if 0 <= i < len(q) and q[i]["state"] != "running":
            q.pop(i)
            self._fill()

    def _clear(self):
        q = self.q()
        q[:] = [j for j in q if j["state"] in ("waiting", "running")]
        self._fill()

    def _start(self):
        self.w.queue_start()
        self._fill()

    def done(self, r):
        self.tick.stop()
        super().done(r)
