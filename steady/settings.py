"""Persistent settings + the Settings dialog."""
import os

from PySide6.QtCore import Qt, QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from . import theme as T
from .errors import LOG_DIR
from .widgets import InfoButton, Segmented, Toggle, hairline

DEFAULTS = dict(asr_model="auto", asr_lang="app", lang="", tour_step=0, theme="dark", mode="simple", first_run=True, guide_done=False, ui_scale=0.85, spring=True, intro=True, proxy=True, preview_w=960, quality="High", encoder="auto", out_dir="", precise=True,
                ai_device="auto", ai_engine="photo", perf="auto", recent="", photo_export="",
                live_scope=True, preview_sound=True, help_icons7=False, media_bin=False, export_preset="", update_repo="", update_beta=True, seen_version="", update_check=True, update_skip="",
                update_last=0, text_presets="",
                brand="", client_name="", hour_rate="", currency="", platforms="", export_brand=False, export_loud=True,
                export_review=False, caption_style="highlight", adv_tools=False,
                brands="", export_subs=False, export_kit="", handover_zip=False, notes="")   # Max: brand is JSON text, platforms comma-separated
PERF_MODES = [("AUTO", "auto"), ("QUALITY", "quality"), ("BALANCED", "balanced"), ("ECO", "eco")]
ENCODERS = [("AUTO", "auto"), ("CPU", "libx264"), ("NVIDIA", "h264_nvenc"), ("INTEL", "h264_qsv"), ("AMD", "h264_amf")]
PREVIEWS = [540, 720, 960, 1280]
QUALITIES = ["Draft", "Good", "High", "Max"]


class Store:
    def __init__(self):
        self.q = QSettings("Steady", "Steady")

    def get(self, k):
        d = DEFAULTS[k]
        v = self.q.value(k, d)
        if isinstance(d, bool):
            return v if isinstance(v, bool) else str(v).lower() == "true"
        if isinstance(d, int):
            try:
                return int(v)
            except (TypeError, ValueError):
                return d
        return v if v is not None else d

    def set(self, k, v):
        self.q.setValue(k, v)

    def recents(self):
        raw = self.get("recent") or ""
        return [p for p in raw.split("\n") if p and os.path.isfile(p)][:6]

    def push_recent(self, path):
        r = [path] + [p for p in self.recents() if p != path]
        self.set("recent", "\n".join(r[:6]))


class SettingsDialog(QDialog):
    def __init__(self, store: Store, ai_available: bool, parent=None):
        super().__init__(parent)
        from .widgets import pop_in as _pop
        _pop(self)
        self.s = store
        self.setWindowTitle("Settings")
        from . import i18n
        self.setMinimumSize(820 if i18n.LANG == "en" else 900, 560)   # other languages run longer
        self.setObjectName("root")
        from PySide6.QtWidgets import QListWidget, QScrollArea, QStackedWidget
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)
        # left: the sections
        navw = QWidget()
        navw.setFixedWidth(210)
        navw.setStyleSheet(f"background:{T.PANEL};")
        nv = QVBoxLayout(navw)
        nv.setContentsMargins(16, 22, 12, 16)
        nv.setSpacing(14)
        from .dots import DotHeading
        nv.addWidget(DotHeading("Settings", cell=2.6))
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setStyleSheet(f"QListWidget#nav {{ background: transparent; border: none; padding: 0; }}"
                               f"QListWidget#nav::item {{ padding: 8px 10px; border-radius: 7px; margin: 1px 0; }}"
                               f"QListWidget#nav::item:selected {{ background: {T.OVER}; color: {T.TEXT}; }}")
        nv.addWidget(self.nav, 1)
        body.addWidget(navw)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        scr = QApplication.primaryScreen()
        if scr is not None:
            self.resize(self.minimumWidth(), min(720, int(scr.availableGeometry().height() * 0.8)))
        self.pages = {}
        from .icons import icon as _icon
        for name, ic in (("General", "settings"), ("Performance", "gauge"), ("Preview and sound", "monitor-play"),
                         ("Export", "share"), ("Updates and help", "refresh-cw")):
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QScrollArea.NoFrame)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            inner = QWidget()
            sc.setWidget(inner)
            pl = QVBoxLayout(inner)
            pl.setContentsMargins(28, 24, 28, 16)
            pl.setSpacing(14)
            head = QLabel(name)
            head.setStyleSheet("font-size: 19px; font-weight: 700;")
            pl.addWidget(head)
            self.pages[name] = pl
            self.stack.addWidget(sc)
            from PySide6.QtWidgets import QListWidgetItem
            it = QListWidgetItem(_icon(ic, T.MUTED, 16), i18n.t(name))
            self.nav.addItem(it)
        from .widgets import crossfade as _xf
        self.nav.currentRowChanged.connect(lambda i: _xf(self.stack, lambda: self.stack.setCurrentIndex(i), 160, 10))
        self.nav.setCurrentRow(0)
        PAGE_OF = {"Performance": "Performance", "Preview width": "Performance", "Light preview copy": "Performance",
                   "Subject tracking": "Performance", "AI upscaler runs on": "Performance", "Encoder": "Performance",
                   "UI spring physics": "Performance",
                   "Show live analysis": "Preview and sound", "Sound in preview": "Preview and sound",
                   "Export quality": "Export", "Save exports to": "Export",
                   "Updates": "Updates and help", "Update source": "Updates and help", "Rollback": "Updates and help",
                   "Check for updates": "Updates and help", "Include beta versions": "Updates and help"}

        def row(label, widget, info=None):
            pl = self.pages[PAGE_OF.get(label, "General")]
            box = QVBoxLayout()
            box.setSpacing(5)
            r = QHBoxLayout()
            lb = QLabel(label)
            lb.setStyleSheet("font-size: 13px; font-weight: 600;")
            lb.setMinimumWidth(170)
            r.addWidget(lb)
            r.addWidget(widget, 1)
            box.addLayout(r)
            if info:
                note = QLabel(info)
                note.setObjectName("faint")
                note.setWordWrap(True)
                box.addWidget(note)
            pl.addLayout(box)
            pl.addSpacing(6)

        from . import perf as PERF
        pv = [p[1] for p in PERF_MODES]
        self.perf = Segmented([p[0] for p in PERF_MODES], pv.index(store.get("perf")) if store.get("perf") in pv else 0)
        pr = PERF.profile()
        eco_note = "  ·  this PC: " + ("Eco recommended" if PERF.weak_hardware() else "full quality OK")
        row("Performance", self.perf,
            "Eco makes Steady light enough for weak laptops: smaller preview, capped preview frame rate, "
            "lighter analysis, no animations. Auto measures this computer and picks for you." + eco_note)
        from . import i18n
        from PySide6.QtWidgets import QComboBox
        codes = list(i18n.LANGS)
        self.lang = QComboBox()
        self.lang.addItems([i18n.LANGS[c] for c in codes])
        self.lang.setCurrentIndex(codes.index(store.get("lang")) if store.get("lang") in codes else 0)
        self.lang.index = self.lang.currentIndex
        row("Language", self.lang, "The language of every menu, button and help text. Steady restarts to switch.")
        from . import transcript as _TR
        self.asr_lang = QComboBox()
        self.asr_lang.addItems([i18n.t(lab) for _c, lab in _TR.CAPTION_LANGS])
        al = [c for c, _l in _TR.CAPTION_LANGS]
        self.asr_lang.setCurrentIndex(al.index(store.get("asr_lang")) if store.get("asr_lang") in al else 0)
        self.asr_note = QLabel("")
        self.asr_note.setObjectName("faint")
        self.asr_note.setWordWrap(True)

        def _asr_note():
            code = al[self.asr_lang.currentIndex()]
            lang = _TR.speech_lang(code, store.get("lang") or "en")
            m = _TR.model_for(lang)
            have = _TR.find_model(m) is not None
            self.asr_note.setText((i18n.t("Speech model") + f": Whisper {m}, {_TR.MODEL_MB.get(m, '?')} MB - ")
                                  + (i18n.t("on this computer") if have else i18n.t("downloads once, the first time you make captions")))
        self.asr_lang.currentIndexChanged.connect(lambda _i: _asr_note())
        _asr_note()
        w_ = QWidget(); l_ = QVBoxLayout(w_); l_.setContentsMargins(0, 0, 0, 0); l_.setSpacing(4)
        l_.addWidget(self.asr_lang); l_.addWidget(self.asr_note)
        row("Caption language", w_, "The language people speak in your videos. Set it when it differs from Steady's "
                                     "language - for example Arabic speech with an English interface.")
        self.theme = Segmented(["Dark theme", "Light theme"], 1 if store.get("theme") == "light" else 0)
        self.theme.changed.connect(lambda i: self.live_theme(i))
        row("Appearance", self.theme, "Dark is graphite with Steady green; Light is white paper with a deeper green. "
                                      "Steady restarts to switch and reopens your project.")
        from . import modes as _M
        self.mode = Segmented(["SIMPLE", "PRO", "MAX"], _M.index(store.get("mode")))
        self.adv = Toggle(bool(store.get("adv_tools")))
        row("Advanced tools", self.adv, "Shows Try another version (branches) and Edit with any AI chat (the project as "
                                        "text) on the AI page. Off by default; nothing is lost when off.")
        row("Interface", self.mode, "Simple shows the everyday controls only - best when you are starting out. Pro adds every "
                                    "editing tool. Max adds brand kit, platform exports, client review copies, templates and "
                                    "hours - free for a limited time.")
        self.perf_note = QLabel(f"Active profile: {pr['name'].capitalize()}" + ("  (chosen automatically)" if pr.get("auto") else ""))
        self.perf_note.setObjectName("faint")
        self.pages["Performance"].addWidget(self.perf_note)

        self.spring = Toggle(store.get("spring"))
        self.proxy = Toggle(store.get("proxy"))
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.spring); l.addStretch()
        row("UI spring physics", w, "Master switch for panel slides, fades and spring animations. Turn it off for zero animation latency on slower computers.")
        sizes = ["75%", "85%", "100%", "115%"]
        cur = float(store.get("ui_scale") or 0.85)
        self.uiscale = Segmented(sizes, [0.75, 0.85, 1.0, 1.15].index(cur) if cur in (0.75, 0.85, 1.0, 1.15) else 1)
        row("Interface size", self.uiscale, "How big everything is drawn - text, buttons and panels together. Smaller fits more on screen. Takes effect the next time Steady opens.")
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.proxy); l.addStretch()
        self.scope = Toggle(store.get("live_scope"))
        w2 = QWidget(); l2 = QHBoxLayout(w2); l2.setContentsMargins(0, 0, 0, 0); l2.addWidget(self.scope); l2.addStretch()
        row("Show live analysis", w2, "While Steady analyses a clip, see what it sees: the points it follows, the moving things it ignores, and the camera path as filmed against the steadied one.")
        self.psound = Toggle(store.get("preview_sound"))
        w3 = QWidget(); l3 = QHBoxLayout(w3); l3.setContentsMargins(0, 0, 0, 0); l3.addWidget(self.psound); l3.addStretch()
        row("Sound in preview", w3, "Play the clip's sound while you watch the preview.")
        self.helpi = Toggle(store.get("help_icons7"))
        w4 = QWidget(); l4 = QHBoxLayout(w4); l4.setContentsMargins(0, 0, 0, 0); l4.addWidget(self.helpi); l4.addStretch()
        row("Help buttons", w4, "The small (i) buttons that explain each control. Turn them off once you know your way around for a cleaner screen.")
        row("Light preview copy", w, "For 4K footage Steady makes a small temporary copy so playback is smooth and analysis is faster. Your export always uses the original full-quality video.")
        self.pw = Segmented([str(x) for x in PREVIEWS], PREVIEWS.index(store.get("preview_w")) if store.get("preview_w") in PREVIEWS else 2)
        row("Preview width", self.pw, "Resolution of the preview window. Lower = smoother on slow computers. Has no effect on the exported video.")
        self.q = Segmented([x.capitalize() for x in QUALITIES], QUALITIES.index(store.get("quality")))
        row("Export quality", self.q, "Draft is small and fast. Max is near-lossless and large.")
        enc = [e[1] for e in ENCODERS]
        self.enc = Segmented([e[0] for e in ENCODERS], enc.index(store.get("encoder")) if store.get("encoder") in enc else 0)
        row("Encoder", self.enc, "Auto uses your graphics card when it can (NVIDIA / Intel / AMD) and falls back to the CPU. Pick CPU if you see glitches.")
        self.prec = Segmented(["FAST", "PRECISE"], 1 if store.get("precise") else 0)
        row("Subject tracking", self.prec, "Precise re-checks the subject against its original look on every frame (drift-free, a bit slower). Fast is lighter.")
        self.dev = Segmented(["AUTO", "CPU ONLY"], 0 if store.get("ai_device") == "auto" else 1)
        row("AI upscaler runs on", self.dev, "Auto uses your graphics card through Vulkan (NVIDIA, AMD, Intel). CPU only works everywhere but is much slower.")
        self.out = QLabel(store.get("out_dir") or "Next to the video")
        self.out.setObjectName("muted")
        b = QPushButton("CHOOSE"); b.clicked.connect(self.pick)
        c = QPushButton("RESET"); c.clicked.connect(lambda: (store.set("out_dir", ""), self.out.setText("Next to the video")))
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.out, 1); l.addWidget(b); l.addWidget(c)
        row("Save exports to", w)
        # ---- updates
        from . import version_label as _vl
        from . import updater as U
        from PySide6.QtWidgets import QLineEdit
        from . import i18n as _i
        self.upd_auto = Toggle(store.get("update_check"))
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.upd_auto); l.addStretch()
        row("Update automatically", w, "Each time Steady opens (and every few hours) it asks GitHub for a newer version - one small "
                                       "request, nothing about you is sent - and installs it by itself. It restarts on its own only when "
                                       "nothing is open; otherwise the new version is there next time. Off: you choose when.")
        self.upd_beta = Toggle(store.get("update_beta"))
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.upd_beta); l.addStretch()
        row("Include beta versions", w, "Get test versions before everyone else. They may still have rough edges.")
        self.upd_repo = QLineEdit(store.get("update_repo") or U.source(None))
        self.upd_repo.setPlaceholderText("owner/repository")
        self.upd_btn = QPushButton("Check now")
        self.upd_btn.setObjectName("primary")
        self.upd_btn.clicked.connect(self.check_updates)
        w = QWidget(); l = QHBoxLayout(w); l.setContentsMargins(0, 0, 0, 0); l.addWidget(self.upd_repo, 1); l.addWidget(self.upd_btn)
        row("Update source", w, "The GitHub repository whose Releases Steady updates from, written as owner/repository.")
        self.upd_stat = QLabel(_i.t("This is Steady") + f" {_vl()}.")
        self.upd_stat.setObjectName("muted")
        self.upd_stat.setWordWrap(True)
        self.pages["Updates and help"].addWidget(self.upd_stat)
        if U.running_from_update():
            back = QPushButton("Use the installed version")
            back.clicked.connect(lambda: (U.forget_updates(), self.upd_stat.setText("Restart Steady to go back to the installed version.")))
            row("Rollback", back, "Removes the updates downloaded inside Steady; the version from your last Setup starts next time.")
        self.pages["Updates and help"].addSpacing(10)
        self.pages["Updates and help"].addWidget(hairline())
        hh = QLabel(_i.t("Help"))
        hh.setStyleSheet("font-size: 15px; font-weight: 700;")
        self.pages["Updates and help"].addWidget(hh)
        util = QHBoxLayout()                       # helpers on their own row so nothing is clipped
        rep = QPushButton("Report a problem")
        rep.setIcon(_icon("bug", T.TEXT, 15))
        rep.clicked.connect(lambda: __import__("steady.feedback", fromlist=["x"]).report(self))
        lg = QPushButton("Log folder")
        lg.setIcon(_icon("folder-open", T.TEXT, 15))
        lg.clicked.connect(lambda: (os.makedirs(LOG_DIR, exist_ok=True), QDesktopServices.openUrl(QUrl.fromLocalFile(LOG_DIR))))
        tour = QPushButton("Replay tour")
        tour.setIcon(_icon("graduation-cap", T.TEXT, 15))
        tour.clicked.connect(self.replay_tour)
        setup = QPushButton("Run setup again")
        setup.setIcon(_icon("rotate-ccw", T.TEXT, 15))
        setup.clicked.connect(self.rerun_setup)
        for b in (rep, lg, tour, setup):
            util.addWidget(b, 1)
        self.pages["Updates and help"].addLayout(util)
        st = QLabel((_i.t("AI upscaler runs on") + " " + _i.t("this computer") if ai_available
                     else _i.t("AI upscaler unavailable: assets/models is missing, or onnxruntime is not installed."))
                    + f"\n{_i.t('Log folder')}: {LOG_DIR}")
        st.setObjectName("faint")
        self.pages["Updates and help"].addWidget(st)
        for pl in self.pages.values():
            pl.addStretch(1)
        r = QHBoxLayout()
        r.setContentsMargins(26, 12, 26, 14)
        r.addStretch()
        cancel, ok = QPushButton("CANCEL"), QPushButton("SAVE")
        ok.setObjectName("primary")
        cancel.clicked.connect(self.reject); ok.clicked.connect(self.save)
        r.setSpacing(8)
        r.addWidget(cancel); r.addWidget(ok)
        outer.addWidget(hairline())
        outer.addLayout(r)

    def _repo_text(self):
        """Accept a pasted GitHub link too: https://github.com/owner/repo(.git)/... -> owner/repo."""
        import re
        t = self.upd_repo.text().strip()
        m = re.search(r"github\.com[/:]([^/\s]+)/([^/\s#?]+)", t)
        if m:
            t = f"{m.group(1)}/{m.group(2)}"
        t = t[:-4] if t.endswith(".git") else t
        from . import updater as U
        return t if U.valid_repo(t) else ""

    def check_updates(self):
        win = self.parent()
        repo = self._repo_text()
        if self.upd_repo.text().strip() and not repo:
            from . import i18n as _i
            self.upd_stat.setText(_i.t("That does not look like owner/repository."))
            return
        self.upd_repo.setText(repo)
        self.s.set("update_repo", repo)
        self.s.set("update_beta", self.upd_beta.isChecked())
        if win is not None and hasattr(win, "check_updates"):
            self.upd_stat.setText("Checking...")
            win.check_updates(manual=True, report=self.upd_stat.setText)

    def replay_tour(self):
        """Close Settings and start the coach-mark tour on the main window."""
        self.s.set("guide_done", False)
        win = self.parent()
        self.accept()
        if win is not None and hasattr(win, "start_guide"):
            win.start_guide()

    def rerun_setup(self):
        from .onboard import SetupWizard
        win = self.parent()
        self.accept()
        wiz = SetupWizard(self.s, win)
        wiz.exec()
        if win is not None:
            T.apply(self.s.get("theme"))
            app = QApplication.instance()
            if app:
                app.setStyleSheet(T.qss())
            if hasattr(win, "refresh_icons"):
                win.refresh_icons()
            if hasattr(win, "set_mode"):
                win.set_mode(self.s.get("mode"))
            if getattr(wiz, "want_tour", False) and hasattr(win, "start_guide"):
                win.start_guide()

    def live_theme(self, i):
        """Preview the palette immediately; `save` persists it, `reject` puts the old one back."""
        T.apply("light" if i == 1 else "dark")
        app = QApplication.instance()
        if app:
            app.setStyleSheet(T.qss())
        for w in app.allWidgets() if app else []:
            w.update()

    def reject(self):
        T.apply(self.s.get("theme"))
        app = QApplication.instance()
        if app:
            app.setStyleSheet(T.qss())
            for w in app.allWidgets():
                w.update()
        super().reject()

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, "Save exports to")
        if d:
            self.s.set("out_dir", d)
            self.out.setText(d)

    def save(self):
        s = self.s
        s.set("perf", PERF_MODES[self.perf.index()][1])
        s.set("spring", self.spring.isChecked()); s.set("ui_scale", [0.75, 0.85, 1.0, 1.15][self.uiscale.index()]); s.set("proxy", self.proxy.isChecked())
        s.set("preview_w", PREVIEWS[self.pw.index()]); s.set("quality", QUALITIES[self.q.index()])
        new_theme = "light" if self.theme.index() == 1 else "dark"
        self.theme_changed = new_theme != (s.get("theme") if s.get("theme") in ("dark", "light") else "dark")
        s.set("theme", new_theme); s.set("mode", ("simple", "pro", "max")[self.mode.index()]); s.set("adv_tools", self.adv.isChecked())
        from . import i18n
        new_lang = list(i18n.LANGS)[self.lang.index()]
        self.lang_changed = new_lang != (s.get("lang") or "en")
        s.set("lang", new_lang)
        from . import transcript as _TR
        s.set("asr_lang", [c for c, _l in _TR.CAPTION_LANGS][self.asr_lang.currentIndex()])
        s.set("encoder", ENCODERS[self.enc.index()][1]); s.set("precise", self.prec.index() == 1)
        s.set("ai_device", "auto" if self.dev.index() == 0 else "cpu")
        s.set("live_scope", self.scope.isChecked()); s.set("preview_sound", self.psound.isChecked())
        s.set("help_icons7", self.helpi.isChecked())
        from .widgets import InfoButton
        InfoButton.show_all(self.parent().window() if self.parent() else None, self.helpi.isChecked())
        s.set("update_check", self.upd_auto.isChecked())
        s.set("update_beta", self.upd_beta.isChecked())
        s.set("update_repo", self._repo_text())
        self.accept()
