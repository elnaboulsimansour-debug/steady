"""The main window's side of Max: the Business sheet, templates, review copies, brand on new titles, hours.

Mixed into Main (app.py) like the other mixins. Everything here does nothing unless the workspace is Max."""
import dataclasses
import json
import os
import time

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication

from . import business as B
from . import i18n
from . import modes as M


class _Activity(QObject):
    """Notes the time of the last mouse or key press anywhere in Steady (for the hours counter)."""
    KINDS = (QEvent.MouseButtonPress, QEvent.KeyPress, QEvent.Wheel)

    def __init__(self):
        super().__init__()
        self.last = time.monotonic()

    def eventFilter(self, o, e):
        if e.type() in self.KINDS:
            self.last = time.monotonic()
        return False


def _jsonable(d):
    out = {}
    for k, v in d.items():
        try:
            json.dumps(v)
            out[k] = v
        except (TypeError, ValueError):
            continue
    return out


class MaxMixin:
    HOURS_TICK = 15                                            # seconds between counts

    # ------------------------------------------------------------ workspace
    def is_max(self):
        return M.is_max(getattr(self, "mode", "simple"))

    def open_business(self, tab=0):
        from .business_sheet import BusinessSheet
        if self.cl is not None and not self.is_photo():
            self.cl.settings = self.capture()
        BusinessSheet(self, tab).exec()

    # ------------------------------------------------------------ hours
    def hours_init(self):
        self.hours = B.Hours()
        self._activity = _Activity()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._activity)
        self._hours_timer = QTimer(self, interval=self.HOURS_TICK * 1000)
        self._hours_timer.timeout.connect(self._hours_tick)
        self._hours_timer.start()
        self._hours_dirty = 0

    def project_key(self):
        """(key, name) of the open project for the hours list: the first clip's file stands for the project."""
        if not self.project.clusters:
            return None, ""
        path = os.path.normcase(os.path.abspath(self.project.clusters[0].take.path))
        name = self.project.name if self.project.name and self.project.name != "Untitled" else \
            os.path.splitext(os.path.basename(path))[0]
        return path, name

    def _hours_tick(self):
        if not self.is_max():
            return
        app = QApplication.instance()
        if app is None or app.applicationState() != __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.ApplicationActive:
            return
        if time.monotonic() - self._activity.last > B.Hours.IDLE:
            return
        key, name = self.project_key()
        if not key:
            return
        self.hours.add(key, name, self.HOURS_TICK)
        self._hours_dirty += 1
        if self._hours_dirty >= 4:                             # write about once a minute
            self.hours_flush()

    def hours_flush(self):
        if getattr(self, "_hours_dirty", 0):
            try:
                self.hours.save()
            except OSError:
                pass
            self._hours_dirty = 0

    # ------------------------------------------------------------ brand on new titles
    def brand_title(self, it):
        """A brand-new first title in Max starts in the brand's first colour and typeface."""
        if not self.is_max():
            return
        b = B.brand_of(self.store)
        if b["colors"]:
            it.color = b["colors"][0]
        if b["font"]:
            it.family = b["font"]

    # ------------------------------------------------------------ templates
    def save_template(self, name):
        if not self.project.clusters:
            return None
        if self.cl is not None and not self.is_photo():
            self.cl.settings = self.capture()
        c0 = self.cl or self.project.clusters[0]
        texts = [_jsonable(dataclasses.asdict(x)) for x in self.project.texts]
        au = _jsonable({k: v for k, v in dataclasses.asdict(c0.audio).items() if k != "replace"})
        extras = dict(anim=c0.anim, transition=dict(self.project.clusters[-1].transition) if len(self.project.clusters) > 1 else {},
                      audio=au)
        path = B.save_template(name, c0.settings or self.capture(), texts, self.project.length, extras)
        self.toast.say(i18n.t("Template saved") + f": {name}", "done")
        return path

    def apply_template(self, path):
        """Put a template on every clip of the open video. One Undo takes it all back."""
        from .project import AudioRack, TextItem
        try:
            d = B.load_template(path)
        except (OSError, ValueError):
            self.toast.say(i18n.t("That template could not be read."), "error")
            return False
        if not self.project.clusters or self.is_photo():
            return False
        self.push_undo()
        from .app import DEFAULT
        st = {}
        for k, v in (d.get("settings") or {}).items():     # only known settings, of the right type
            ref = DEFAULT.get(k, None) if k in DEFAULT else None
            if k not in DEFAULT:
                continue
            if ref is None or isinstance(v, type(ref)) or (isinstance(ref, (int, float)) and isinstance(v, (int, float))
                                                            and not isinstance(v, bool) and not isinstance(ref, bool)):
                st[k] = v
        if st.get("look_path") and not os.path.isfile(st["look_path"]):
            st["look_path"] = ""                               # a look picture that is gone: keep the rest
        ex = d.get("extras") or {}
        afields = {f.name for f in dataclasses.fields(AudioRack)}
        for i, c in enumerate(self.project.clusters):
            c.settings = dict(c.settings or {}, **st)          # the template's look over the clip's own settings
            if ex.get("anim"):
                c.anim = ex["anim"]
            if i and ex.get("transition"):
                c.transition = dict(ex["transition"])
            if isinstance(ex.get("audio"), dict):
                a = {k: v for k, v in ex["audio"].items() if k in afields}
                c.audio = AudioRack(**dict(a, replace=c.audio.replace))
        if ex.get("music"):                                    # built-in templates bring one of Steady's tracks
            from . import music as MU
            p = MU.builtin(str(ex["music"]))
            if p:
                self.project.music = dict(MU.DEFAULT, path=p)
        tfields = {f.name for f in dataclasses.fields(TextItem)}
        placed = B.place_texts(d.get("texts") or [], float(d.get("length") or 0), self.project.length)
        if d.get("builtin"):                                   # Steady's own titles, in the app's language
            for x in placed:
                x["text"] = i18n._tr(x.get("text", ""))
                if i18n.LANG in ("ar", "ur") and x.get("preset") != "kufi":
                    x["family"] = "Ibm Plex Sans Arabic"
                elif i18n.LANG == "hi":
                    x["family"] = "Noto Sans Devanagari"
        self.project.texts = [TextItem(**{k: v for k, v in x.items() if k in tfields}) for x in placed]
        self.set_project(self.project)
        self.toast.say(i18n.t("Template applied") + f": {d.get('name', '')}", "done")
        return True

    # ------------------------------------------------------------ templates for everyone, music
    def open_templates(self):
        from .templates_sheet import TemplatesSheet
        TemplatesSheet(self).exec()

    def use_template(self, path):
        """With a video open: apply. Otherwise: choose clips, open them, then apply once they are ready."""
        if self.project.clusters and not self.is_photo():
            return self.apply_template(path)
        from PySide6.QtWidgets import QFileDialog
        files, _ = QFileDialog.getOpenFileNames(self, i18n.t("Choose your clips"), "",
                                                "Video (*.mp4 *.mov *.mkv *.avi *.m4v *.webm *.mts)")
        if not files:
            return False
        self.open_paths(files, "home")

        def later(n=0):
            if (self.busy or not self.project.clusters) and n < 600:
                QTimer.singleShot(300, lambda: later(n + 1))
                return
            if self.project.clusters:
                self.apply_template(path)
        QTimer.singleShot(500, later)
        return True

    def open_music(self):
        if not self.project.clusters:
            self.toast.say(i18n.t("Open a video first."), "info")
            return
        from .music_sheet import MusicSheet
        MusicSheet(self).exec()

    # ------------------------------------------------------------ review copies
    def make_review(self, src):
        if self.busy:
            return
        client = self.store.get("client_name") or ""
        stem = os.path.splitext(src)[0]
        out, csv_path = stem + "_review.mp4", stem + "_shotlist.csv"
        clips = [(c.start, c.end, c.take.label) for c in self.project.clusters]
        titles = [(x.start, x.start + x.dur, x.text) for x in self.project.texts]
        fps = self.st.fps if getattr(self, "st", None) is not None else 30.0
        name = self.project_key()[1] or os.path.basename(stem)

        def job(pr, cancel):
            B.review_copy(src, out, client, progress=pr, cancel=cancel)
            if clips:
                B.shot_list(csv_path, clips, titles, fps, client, name)

        self._last_out = [out]
        self.start("export", job, "REVIEW COPY", then=lambda: self.say("SAVED  " + os.path.basename(out)))
