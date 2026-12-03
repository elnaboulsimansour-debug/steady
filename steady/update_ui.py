"""The update strip under the header: appears only when a newer Steady exists.

  STEADY 6.2 IS HERE   <first line of the notes>          WHAT'S NEW   LATER   UPDATE
  -> downloading: an LED bar fills
  -> done: RESTART TO FINISH (a small update), or the Setup runs by itself and reopens Steady (a big one)
"""
import threading
import time

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from . import i18n
from . import theme as T
from . import updater as U
from .dots import DotLabel


class _Leds(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(180, 14)
        self.v = 0.0

    def set(self, v):
        self.v = v
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        n = 30
        for i in range(n):
            c = QColor(T.GREEN) if i < self.v * n else QColor(T.LINE2)
            p.setBrush(c)
            p.drawEllipse(QPointF(3 + i * 6, 7), 2.2, 2.2)


class UpdateBar(QWidget):
    _found = Signal(object, str)          # (info or None, error)
    _prog = Signal(float)
    _done = Signal(str, str)              # (path, error)

    def __init__(self, win):
        super().__init__()
        self.win, self.info, self.report, self.manual, self.busy = win, None, None, False, False
        self.setObjectName("updateBar")
        self.setStyleSheet(f"QWidget#updateBar {{ background: {T.PANEL}; border-bottom: 1px solid {T.LINE}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 8, 18, 8)
        h.setSpacing(12)
        self.title = DotLabel("UPDATE", cell=2.2, color=T.GREEN)
        self.text = QLabel("")
        self.text.setObjectName("muted")
        self.leds = _Leds()
        self.leds.hide()
        self.b_notes = QPushButton(i18n.t("What's new"))
        self.b_later = QPushButton(i18n.t("Later"))
        self.b_go = QPushButton(i18n.t("Update"))
        self.b_go.setObjectName("primary")
        self.b_notes.clicked.connect(self.show_notes)
        self.b_later.clicked.connect(self.later)
        self.b_go.clicked.connect(self.go)
        for w in (self.title, self.text):
            h.addWidget(w)
        h.addStretch(1)
        for w in (self.leds, self.b_notes, self.b_later, self.b_go):
            h.addWidget(w)
        self._found.connect(self._on_found)
        self._prog.connect(self.leds.set)
        self._done.connect(self._on_done)
        self.hide()

    # ------------------------------------------------------------------ checking
    def check(self, manual=False, report=None):
        if self.busy:
            return
        self.manual, self.report = manual, report
        store = self.win.store
        repo = U.source(store)
        if not repo:
            if report:
                report(i18n.t("Updates are not set up yet: add the GitHub repository in Settings > Updates."))
            return
        beta = bool(store.get("update_beta"))

        def work():
            try:
                info = U.check(repo, beta=beta)
                self._found.emit(info, "")
            except Exception as e:                       # noqa - offline, rate limited, no such repo
                self._found.emit(None, str(e))
        store.set("update_last", time.time())
        threading.Thread(target=work, daemon=True).start()

    def _on_found(self, info, err):
        rep = self.report
        if err:
            if rep:
                rep(i18n.t("Could not reach the update server") + f" ({err[:60]})")
            return
        if info is None:
            if rep:
                rep(i18n.t("You have the latest version") + f" ({U.running_version()})")
            return
        if not self.manual and self.win.store.get("update_skip") == info["version"]:
            return
        self.info = info
        kind = U.plan(info)
        if rep:
            rep(i18n.t("Steady") + f" {info['version']} " + i18n.t("is available"))
        if kind is None:
            self.text.setText(i18n.t("Steady") + f" {info['version']} " + i18n.t("is out - this computer needs the full download from the release page."))
            self.b_go.setText(i18n.t("Open page"))
        else:
            first = (U.notes_text(info, 90).splitlines() or [""])[0]
            size = (info.get(kind) or {}).get("size", 0)
            from steady import version_label as _vl
            self.text.setText(f"{i18n.t('Steady')} {_vl(info['version'])} {i18n.t('is here')}   ·   {first}" +
                              (f"   ·   {size / 1e6:.0f} MB" if size else ""))
            self.b_go.setText(i18n.t("Update"))
        self.title.setText(f"V{info['version']}")
        self.show()

    # ------------------------------------------------------------------ actions
    def show_notes(self):
        if self.info:
            QMessageBox.information(self, f"Steady {self.info['version']}", U.notes_text(self.info, 3000) or self.info.get("page", ""))

    def later(self):
        if self.info:
            self.win.store.set("update_skip", self.info["version"])
        self.hide()

    def go(self):
        if not self.info or self.busy:
            return
        kind = U.plan(self.info)
        if kind is None:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl(self.info.get("page") or f"https://github.com/{U.source(self.win.store)}/releases"))
            return
        if kind == "app" and getattr(self.win, "busy", None):
            self.text.setText(i18n.t("Finish the export first, then update."))
            return
        item = self.info[kind]
        self.busy = True
        self.b_go.setEnabled(False)
        self.b_later.hide()
        self.b_notes.hide()
        self.leds.show()
        self.text.setText(i18n.t("Downloading") + f" Steady {self.info['version']}...")
        info = self.info

        def work():
            try:
                path = U.download(item, self._prog.emit)
                if kind == "app":
                    U.install_app(path, info["version"])
                self._done.emit(path, "")
            except Exception as e:                       # noqa
                self._done.emit("", str(e))
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, path, err):
        self.busy = False
        self.b_go.setEnabled(True)
        if err:
            self.leds.hide()
            self.text.setText(i18n.t("Update failed - nothing was changed.") + f"  {err[:80]}")
            self.b_go.setText(i18n.t("Try again"))
            return
        kind = U.plan(self.info)
        if kind == "app":
            self.text.setText(f"Steady {self.info['version']} " + i18n.t("is ready. Restart to finish - your project is saved."))
            self.b_go.setText(i18n.t("Restart now"))
            self.b_go.clicked.disconnect()
            self.b_go.clicked.connect(self.restart)
        elif kind == "setup":
            self.text.setText(i18n.t("Installing - Steady closes and opens again by itself..."))
            QTimer.singleShot(900, lambda: (U.run_setup(path), self._quit()))
        else:
            self.text.setText(i18n.t("Downloaded. Drag the new Steady into Applications."))
            U.reveal(path)

    def _quit(self):
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    def restart(self):
        try:
            if hasattr(self.win, "autosave"):
                self.win.autosave()
        except Exception:                                # noqa
            pass
        U.restart()
