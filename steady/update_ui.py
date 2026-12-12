"""The update strip under the header: appears only when a newer Steady exists.

Automatic (Settings > Updates > Update automatically, on by default): a found update downloads and installs by
itself in the background, the strip showing an LED bar. When it is in:
  - nothing open (Home, no export running): Steady restarts into the new version after a 5-second countdown
    that can be cancelled;
  - in the middle of work: RESTART NOW, and if you don't, the new version is simply there next time you open it.
A release that needs the full Setup downloads by itself too, then asks before installing (Steady has to close).
Manual (the toggle off, or Check for updates): the old way - UPDATE, then RESTART.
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
        self.auto = False
        self._count = None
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
        self.auto = False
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
        if kind in ("app", "setup") and self.win.store.get("update_check") and not self.busy:
            self.auto = True
            QTimer.singleShot(400, self.go)                          # no button to press: it just updates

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
            if self.auto:                                            # an export is running: try again when it ends
                QTimer.singleShot(20000, self.go)
                return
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
                elif kind == "mac" and U.can_replace_mac():
                    try:                                 # copy the new app next to this one; swapped when Steady closes
                        info["mac_new"] = U.prepare_mac(path)
                    except Exception:                    # noqa - falls back to "drag it into Applications"
                        info["mac_new"] = None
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
        from steady import version_label as _vl
        name = f"Steady {_vl(self.info['version'])}"
        self.leds.hide()
        if kind == "app":
            self.b_go.setText(i18n.t("Restart now"))
            self.b_go.clicked.disconnect()
            self.b_go.clicked.connect(self.restart)
            if self.auto and self._idle():
                self._count = 5                                      # nothing open: restart into it by itself
                self.b_later.setText(i18n.t("Cancel"))
                self.b_later.show()
                self.b_later.clicked.disconnect()
                self.b_later.clicked.connect(self._cancel_count)
                self._tick_count()
            else:
                self.text.setText(name + " " + i18n.t("is installed. Restart now, or it opens next time you start Steady."))
        elif kind == "setup":
            if self.auto:                                            # a big one: ask, Steady has to close for it
                self.text.setText(name + " " + i18n.t("is downloaded. Install it now? Steady closes and opens again."))
                self.b_go.setText(i18n.t("Install now"))
                self.b_go.clicked.disconnect()
                self.b_go.clicked.connect(lambda: self._run_setup(path))
                return
            self._run_setup(path)
        elif kind == "mac" and self.info.get("mac_new"):
            new = self.info["mac_new"]                               # like the Windows Setup: Steady closes and reopens
            if self.auto:
                self.text.setText(name + " " + i18n.t("is downloaded. Install it now? Steady closes and opens again."))
                self.b_go.setText(i18n.t("Install now"))
                self.b_go.clicked.disconnect()
                self.b_go.clicked.connect(lambda: self._swap_mac(new, path))
                return
            self._swap_mac(new, path)
        else:
            self.text.setText(i18n.t("Downloaded. Drag the new Steady into Applications."))
            U.reveal(path)

    def _idle(self):
        """Nothing would be interrupted by a restart: on Home, no job running."""
        w = self.win
        return not getattr(w, "busy", None) and getattr(w, "stack", None) is not None and w.stack.currentIndex() == 0

    def _tick_count(self):
        if self._count is None:
            return
        if self._count <= 0 or not self._idle():
            if self._idle():
                self.restart()
            else:                                                    # work started meanwhile: wait for the button
                self._cancel_count()
            return
        from steady import version_label as _vl
        self.text.setText(f"Steady {_vl(self.info['version'])} " + i18n.t("is installed - restarting in") + f" {self._count}...")
        self._count -= 1
        QTimer.singleShot(1000, self._tick_count)

    def _cancel_count(self):
        from steady import version_label as _vl
        self._count = None
        self.b_later.hide()
        self.text.setText(f"Steady {_vl(self.info['version'])} " + i18n.t("is installed. Restart now, or it opens next time you start Steady."))

    def _run_setup(self, path):
        self.text.setText(i18n.t("Installing - Steady closes and opens again by itself..."))
        QTimer.singleShot(900, lambda: (U.run_setup(path), self._quit()))

    def _swap_mac(self, new, dmg):
        self.text.setText(i18n.t("Installing - Steady closes and opens again by itself..."))
        try:
            if hasattr(self.win, "autosave"):
                self.win.autosave()
        except Exception:                                # noqa
            pass
        try:
            U.swap_mac(new)
        except Exception:                                # noqa - could not start the swap: the old way still works
            self.text.setText(i18n.t("Downloaded. Drag the new Steady into Applications."))
            U.reveal(dmg)
            return
        QTimer.singleShot(900, self._quit)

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
