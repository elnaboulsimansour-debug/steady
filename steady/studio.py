"""StudioMixin: everything that turns Steady from a stabilizer into an editor (mixed into app.Main)."""
import os
import re
import traceback

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .widgets import FitButton

from . import i18n
from . import manifest as MF
from . import theme as T
from . import neural_fill, pacing as PC, transcript as TR
from .errors import log
from .multiverse import Multiverse
from .studio_panels import ManifestPanel, MultiverseView, TranscriptPanel
from .widgets import InfoButton, Segmented, TickSlider, Toggle, hairline, section

from .join import TRANS_LABELS, TRANS_TYPES   # defined next to the FFmpeg xfade mapping
ANIM_TYPES = ["none", "slow_zoom", "punch_in", "drift"]
STUDIO_INFO = dict(
    transcript="The words of your clips as a document. Click a word to jump there, drag or shift-click to select, press Delete: the words And the video under them are removed and everything after ripples up. Ctrl+Z brings them back.",
    transcribe="Runs Whisper locally on this computer (first use downloads the speech model once, after that it is offline).",
    deadair="Finds silent gaps straight from the audio - works without any speech model.",
    purge="One click: removes ums, ahs and dead air. Pauses keep a short natural beat.",
    manifest="Your whole project as text: clips, cuts, looks, transitions, titles, audio - with plain-language descriptions and a guide that tells an AI exactly how to edit it. Copy it to an AI, paste the answer back, press Apply: the timeline is rebuilt. Invalid text changes nothing.",
    multiverse="Fork your edit into branches, compare any two side by side, and merge only the winning cuts (a time range, or everything).",
    pacing="Colours the timeline by retention: green = engaging, yellow = okay, red = slow or static (little motion, few cuts, flat audio).",
    gyro="Uses the camera's own motion sensor (GoPro, or a Gyroflow .gcsv/Csv file) for a true 3-D correction. Axes, timing and focal length are calibrated automatically from the picture.",
    aifill="With Fill edges: whatever the neighbouring frames cannot cover is painted by a neural network (LaMa). Needs a one-time ~200 MB model download.",
    autotune="Measures your footage and recommends smoothness, edges, horizon and wobble settings, then applies them.",
    trans="How this clip is entered from the previous one. Applied on export.",
    anim="A slow move on the finished clip: slow zoom, punch-in or drift. Applied on export and in the preview.",
    split="Cut the clip under the playhead in two (S).", undo="Undo (Ctrl+Z) / redo (Ctrl+Y).",
    speed="Play the clip faster or slower. The same part of your footage plays; the clip gets shorter or longer on the timeline. Slow motion gets smooth new in-between frames on export.",
    ramp="A speed curve over the clip - slow-motion moments, speed-ups, a freeze. Hover a ramp to see its curve: tall = fast, short = slow.",
)


class RampCurve(QWidget):
    """The selected speed curve as an Led strip: tall columns = fast, short = slow. Hovering a ramp previews it."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(54)
        self.ramp, self.speed, self.hover = "none", 1.0, None

    def set(self, ramp, speed):
        self.ramp, self.speed = ramp, speed
        self.update()

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Enter:
            self.hover = getattr(obj, "_ramp", None)
            self.update()
        elif e.type() == QEvent.Leave:
            self.hover = None
            self.update()
        return False

    def paintEvent(self, e):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QPainter
        from . import speed as SP
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        ramp = self.hover or self.ramp
        cols, rows, pitch = max(8, int(self.width() / 6)), 8, 6.0
        v = SP.profile(ramp, (np.arange(cols) + 0.5) / cols) * (1.0 if self.hover else self.speed)
        on, off = QColor(T.GREEN), QColor(T.TEXT)
        off.setAlpha(24)
        if self.hover and self.hover != self.ramp:
            on.setAlpha(150)
        for c in range(cols):
            h = int(round(min(1.0, v[c] / 3.0) * (rows - 1))) + (1 if v[c] > 0.02 else 0)
            for r in range(rows):
                p.setBrush(on if r < h else off)
                p.drawEllipse(QPointF(3 + c * pitch, 4 + (rows - 1 - r) * pitch + 3), 1.7, 1.7)


class StudioMixin:
    # ================================================================= setup
    def _studio_init(self):
        self.hist, self.redo_stack, self.transcripts, self.media, self.pacing = [], [], {}, {}, None
        self.mv, self.mv_view, self._cfs, self._eng_st = None, None, {}, None
        self._man_timer = QTimer(self, singleShot=True, interval=450)
        self._man_timer.timeout.connect(self._validate_manifest)

    def _studio_header(self, h):
        self.studio_btns = []
        for txt, slot in (("TRANSCRIPT", self.open_transcript), ("MANIFEST", self.open_manifest), ("MULTIVERSE", self.open_multiverse)):
            b = QPushButton(txt)
            b.setFixedHeight(30)
            b.clicked.connect(slot)
            h.addWidget(b)
            self.studio_btns.append(b)
            setattr(self, "b_" + txt.lower(), b)

    def _studio_toolbar(self, tb):
        from .icons import icon
        from . import theme as T
        sep = QWidget()
        sep.setFixedSize(1, 18)
        sep.setStyleSheet(f"background:{T.LINE2};")
        tb.addWidget(sep)
        for txt, slot, ic, tip in (("Split", self.split_here, "scissors", "Cut the clip at the playhead  (S)"),):
            b = FitButton(txt, tip)
            b.setObjectName("tool")
            b._icon_name, b._icon_primary = ic, False
            b.setIcon(icon(ic, T.TEXT, 15))
            self._icon_btns = getattr(self, "_icon_btns", []) + [b]
            b.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            b.setFixedHeight(28)
            b.clicked.connect(slot)
            tb.addWidget(b)
        self.b_pace = FitButton("Pacing", "Show where viewers might get bored")
        self.b_pace.setObjectName("tool")
        self.b_pace._icon_name, self.b_pace._icon_primary = "activity", False
        self.b_pace.setIcon(icon("activity", T.TEXT, 15))
        self._icon_btns.append(self.b_pace)
        self.b_pace.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.b_pace.setCheckable(True)
        self.b_pace.setFixedHeight(28)
        self.b_pace.toggled.connect(self.toggle_pacing)
        tb.addWidget(self.b_pace)
        self.b_pace.hide()                     # switched from the AI page (Find the boring parts)

    def _studio_contexts(self):
        self.transcript_p = TranscriptPanel(STUDIO_INFO)
        self.transcript_p.transcribe.connect(self.do_transcribe)
        self.transcript_p.deadair.connect(self.do_deadair)
        self.transcript_p.purge.connect(self.do_purge)
        self.transcript_p.captions.connect(self.make_captions)
        self.transcript_p.flow.deleteRequested.connect(self.delete_words)
        self.transcript_p.flow.seekRequested.connect(self.on_seek)
        self.ix_transcript = self.morph.add(self.transcript_p)
        self.manifest_p = ManifestPanel(STUDIO_INFO)
        self.manifest_p.refresh.connect(self.refresh_manifest)
        self.manifest_p.copy.connect(self.copy_manifest)
        self.manifest_p.apply.connect(self.apply_manifest)
        self.manifest_p.save.connect(self.save_project)
        self.manifest_p.load.connect(self.load_project)
        self.manifest_p.edit.textChanged.connect(lambda: self._man_timer.start())
        self.ix_manifest = self.morph.add(self.manifest_p)

    def _studio_accs(self):
        from .inspector import Accordion, body
        # ---- clip: transition + animation
        from PySide6.QtWidgets import QComboBox
        self.trans_seg = QComboBox()
        self.trans_seg.addItems(TRANS_LABELS)
        self.trans_seg.currentIndexChanged.connect(self._clip_changed)
        self.trans_dur = TickSlider(1, 20, 5, ticks=19, major=5, height=28)
        self.trans_dur.valueChanged.connect(self._clip_changed)
        self.trans_lbl = QLabel("0.5 S")
        self.trans_lbl.setFont(__import__("steady.theme", fromlist=["x"]).mono(11, True, 1))
        self.trans_lbl.setStyleSheet(f"color:{T.GREEN};")
        from .core import CLIP_ANIMS, CLIP_ANIM_LABELS
        self.anim_seg = QComboBox()
        self.anim_seg.addItems(CLIP_ANIM_LABELS)
        self.anim_seg.currentIndexChanged.connect(self._clip_changed)
        from . import speed as SP
        from PySide6.QtWidgets import QGridLayout
        self.speed_seg = Segmented([f"{v:g}x" for v in SP.SPEEDS], index=SP.SPEEDS.index(1.0), rows=2)
        self.speed_seg.changed.connect(self._speed_changed)
        self.ramp_curve = RampCurve()
        rg = QWidget()
        rgl = QGridLayout(rg)
        rgl.setContentsMargins(0, 0, 0, 0)
        rgl.setSpacing(6)
        self.ramp_btns = {}
        for i_, k in enumerate(SP.RAMP_KEYS):
            lab, tip = SP.RAMPS[k]
            b = QPushButton(i18n.t(lab))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setToolTip(i18n.t(tip))
            b.clicked.connect(lambda _=False, kk=k: self._ramp_picked(kk))
            b.installEventFilter(self.ramp_curve)
            b._ramp = k
            rgl.addWidget(b, i_ // 2, i_ % 2)
            self.ramp_btns[k] = b
        self.speed_lbl = QLabel("1x")
        self.speed_lbl.setFont(__import__("steady.theme", fromlist=["x"]).mono(11, True, 1))
        self.speed_lbl.setStyleSheet(f"color:{T.GREEN};")
        clip = [section("Speed", STUDIO_INFO["speed"], self.speed_lbl), self.speed_seg,
                section("Speed ramp", STUDIO_INFO["ramp"]), self.ramp_curve, rg, hairline(),
                section("Transition in", STUDIO_INFO["trans"], self.trans_lbl), self.trans_seg, self.trans_dur,
                section("Clip animation", STUDIO_INFO["anim"]), self.anim_seg, self._move_box()]
        # ---- gyro + AI fill
        self.b_gyro_file, self.b_gyro_vid = FitButton("LOAD GYRO FILE"), FitButton("USE VIDEO'S GYRO")
        for b in (self.b_gyro_file, self.b_gyro_vid):
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.b_gyro_file.clicked.connect(lambda: self.load_gyro(False))
        self.b_gyro_vid.clicked.connect(lambda: self.load_gyro(True))
        gr = QHBoxLayout()
        gr.addWidget(self.b_gyro_file)
        gr.addWidget(self.b_gyro_vid)
        gw = QWidget()
        gw.setLayout(gr)
        self.gyro_on = Toggle(False)
        self.gyro_on.toggled.connect(self.touch)
        self.gyro_stat = QLabel("NO GYRO LOADED")
        self.gyro_stat.setObjectName("muted")
        self.gyro_stat.setWordWrap(True)
        self.gyro_stat.setFont(__import__("steady.theme", fromlist=["x"]).mono(10, True, 0.5))
        self.ai_fill = Toggle(False)
        self.ai_fill.toggled.connect(self._ai_fill_toggled)
        self.b_model = __import__("steady.widgets", fromlist=["x"]).FitButton("DOWNLOAD AI FILL MODEL (200 MB)")
        self.b_model.clicked.connect(self.get_fill_model)
        self.tune_btn = None
        from .app import row
        adv = [section("Camera motion data (gyro)", STUDIO_INFO["gyro"]), gw, row("Use gyro stabilization", self.gyro_on), self.gyro_stat, hairline(),
               section("AI edge fill", STUDIO_INFO["aifill"]), row("Neural fill for Fill edges", self.ai_fill), self.b_model]
        self._model_ui()
        return [Accordion(8, "Clip", body(clip), "Speed and speed ramps, how this clip is entered from the previous one, and a slow camera move.", False), Accordion(9, "Gyro + AI fill", body(adv), STUDIO_INFO["gyro"], False)]

    def _model_ui(self):
        ok = neural_fill.available()
        self.b_model.setVisible(neural_fill.runtime_available() and not ok)
        self.ai_fill.setEnabled(ok)

    # ============================================================== undo / redo
    def snapshot(self):
        return (self.project.clone(), {p: [w.deleted for w in t.words] for p, t in self.transcripts.items()})

    def push_undo(self):
        self.hist.append(self.snapshot())
        self.hist = self.hist[-60:]
        self.redo_stack.clear()
        import time as _t
        labels = getattr(self, "hist_labels", [])
        labels.append(["", _t.strftime("%H:%M")])         # named by the next thing Steady says (say())
        self.hist_labels, self.redo_labels = labels[-60:], []

    def restore(self, snap):
        proj, flags = snap
        for p, fl in flags.items():
            if p in self.transcripts and len(fl) == len(self.transcripts[p].words):
                for w, d in zip(self.transcripts[p].words, fl):
                    w.deleted = d
        self.set_project(proj)

    def undo(self):
        if self.hist and not self.busy:
            self.redo_stack.append(self.snapshot())
            self.restore(self.hist.pop())
            if getattr(self, "hist_labels", None):
                self.redo_labels = getattr(self, "redo_labels", []) + [self.hist_labels.pop()]
            self.say("UNDO")

    def redo(self):
        if self.redo_stack and not self.busy:
            self.hist.append(self.snapshot())
            self.restore(self.redo_stack.pop())
            if getattr(self, "redo_labels", None):
                self.hist_labels = getattr(self, "hist_labels", []) + [self.redo_labels.pop()]
            self.say("REDO")

    def set_project(self, proj):
        """Replace the whole project (undo, manifest apply, branch switch) and rebuild the UI around it."""
        self.stop_play()
        keep = self.cur
        self.project = proj
        self.tlw.p = proj
        self.tlw._y.clear()
        self.tlw._yv.clear()
        self.tlw.select("none", -1)
        self.pv.texts = proj.texts
        self.cl = None
        self.cur = -1
        if proj.clusters:
            self.activate(max(0, min(keep, len(proj.clusters) - 1)))
        self.set_context("none", -1)
        self.update_stats()
        self.refresh_pacing()
        self.tlw.update()

    # ============================================================ edit commands
    def split_here(self):
        if not self.ready() or self.busy:
            return
        t = self.cl.start + self.tl.value() / self.st.fps
        self.push_undo()
        k = self.project.split(t)
        if k is None:
            self.hist.pop()
            self.say("CANNOT SPLIT HERE")
            return
        self.cur = -1
        self.cl = None
        self.activate(k - 1)
        self.tlw.update()
        self.refresh_pacing()
        self.say("SPLIT")

    def delete_selected(self):
        if self.busy or self.cur < 0 or len(self.project.clusters) < 2:
            return
        self.push_undo()
        self.project.ripple_delete(self.cur)
        self.set_project(self.project)

    # ============================================================== pacing
    def toggle_pacing(self, on):
        self.tlw.show_pacing = on
        if on:
            self.refresh_pacing(analyse=True)
        self.tlw.update()

    def refresh_pacing(self, analyse=False):
        if not self.b_pace.isChecked() and not analyse:
            return
        need = [c.take.path for c in self.project.clusters if c.take.path not in self.media]
        if need and not self.busy:
            def job(pr, cancel):
                for k, p in enumerate(dict.fromkeys(need)):
                    self.media[p] = PC.analyze_media(p)
                    pr((k + 1) / len(need))
            self.start("pacing", job, "ANALYSING PACING", then=lambda: self.refresh_pacing(False))
            return
        if all(c.take.path in self.media for c in self.project.clusters):
            self.pacing = PC.project_pacing(self.project, self.media)
            self.tlw.pacing = self.pacing
            self.tlw.update()

    # ============================================================ captions
    def make_captions(self):
        """Auto captions: what is said becomes timed titles in the Captions style (local Whisper, offline once the
        model is on this computer). Runs the transcription first when there is none yet."""
        if self.busy or not self.project.clusters:
            return
        paths = list(dict.fromkeys(c.take.path for c in self.project.clusters))
        if all(p in self.transcripts for p in paths):
            return self._captions_from_transcripts()

        def go(asr):
            def job(pr, cancel):
                for k, p in enumerate(paths):
                    if p not in self.transcripts:
                        self.transcripts[p] = asr(p, lambda v: pr((k + v) / len(paths)), cancel)
            self.start("transcribe", job, i18n.t("Listening for captions"), then=self._captions_from_transcripts)
        self.with_speech_model(go)

    def _captions_from_transcripts(self):
        from .titles import PRESETS, apply_style
        from .project import TextItem
        style = [p for p in PRESETS if p[0] == "caption"][0][2]
        lines = []
        for c in self.project.clusters:
            tr = self.transcripts.get(c.take.path)
            if not tr:
                continue
            lo, hi = c.take.in_s, c.take.in_s + c.length
            ws = [(w.text, c.start + max(0.0, w.start - lo), c.start + max(0.0, w.end - lo)) for w in tr.words
                  if w.kind == "word" and not w.deleted and lo <= (w.start + w.end) / 2 < hi]
            lines += [(txt, a, b, [w for w in ws if a - 1e-3 <= w[1] < b + 1e-3]) for txt, a, b in TR.caption_lines(ws)]
        if not lines:
            self.say(i18n.t("No speech found for captions"))
            return
        self.push_undo()
        self.project.texts = [t for t in self.project.texts if getattr(t, "preset", "") != "caption"]
        from .captions_fx import attach_words
        kst = self.store.get("caption_style") or "highlight"
        for txt, a, b, ws_line in lines:
            it = TextItem(text=txt, start=a, dur=max(0.4, b - a))
            apply_style(it, dict(style))
            it.anim = "fade"
            it.preset = "caption"
            it.words = attach_words(txt, ws_line, a)        # word timings: the spoken word can light up
            it.kstyle = kst if it.words else ""
            if TR.RTL_SCRIPTS.search(txt):
                it.family = "Ibm Plex Sans Arabic"
            elif re.search("[\u0900-\u097f]", txt):
                it.family = "Noto Sans Devanagari"
            self.project.texts.append(it)
        self.tlw.update()
        self.pv.texts = self.project.texts
        self.pv.update()
        self.say(i18n.t("Captions added") + f"  ·  {len(lines)}")

    def caption_style(self, style, colour=""):
        """Every caption with word timings gets this word style (and colour); one Undo takes it back."""
        caps = [t for t in self.project.texts if getattr(t, "words", None)]
        if not caps:
            return
        self.push_undo()
        for t in caps:
            t.kstyle = style
            if colour:
                t.kcolor = colour
        self.store.set("caption_style", style)
        self.pv.update()
        self.tlw.update()

    # ============================================================ transcript
    def open_transcript(self):
        self.set_context("transcript", 0)
        self.rebuild_transcript()

    def rebuild_transcript(self):
        items = []
        for ci, c in enumerate(self.project.clusters):
            tr = self.transcripts.get(c.take.path)
            if not tr:
                continue
            lo, hi = c.take.in_s, c.take.in_s + c.length
            if items:
                items.append(None)
            for i, w in enumerate(tr.words):
                if lo <= (w.start + w.end) / 2 < hi and not w.deleted:
                    items.append(dict(text=w.text, kind=w.kind, key=(c.take.path, i), t=c.start + max(0.0, w.start - lo)))
        self.transcript_p.flow.set_items(items)
        n_f = sum(1 for it in items if it and it["kind"] == "filler")
        n_p = sum(1 for it in items if it and it["kind"] == "pause")
        self.transcript_p.status.setText(f"{sum(1 for it in items if it)} WORDS   {n_f} FILLERS   {n_p} DEAD-AIR GAPS" if items else "")

    def _asr_plan(self):
        """(model, language) for the caption language in Settings."""
        lang = TR.speech_lang(self.store.get("asr_lang"), i18n.LANG)
        return TR.model_for(lang, self.store.get("asr_model")), lang

    def with_speech_model(self, then):
        """Make sure the speech model is on this computer, then call then(asr) with a ready transcriber. The first time,
        say which model and how big it is and ask before downloading; the download shows its progress on the
        Working button and can be cancelled."""
        if not TR.whisper_available():
            QMessageBox.information(self, "Steady", i18n.t("The speech recogniser is not installed. Install Steady again "
                                                          "with the Setup, or use Find dead air, which needs no model."))
            return
        model, lang = self._asr_plan()
        names = dict(TR.CAPTION_LANGS)

        def build():
            try:
                asr = TR.WhisperTranscriber(model, language=lang)
            except Exception as e:                       # noqa
                log(traceback.format_exc())
                self.toast.say(i18n.t("The speech model could not be loaded") + f": {e}", "error")
                return
            then(asr)
        if TR.find_model(model) is not None:
            return build()
        mb = TR.MODEL_MB.get(model, 0)
        msg = (i18n.t("Captions for this language need a speech model:") + f"\n\nWhisper {model}  ·  {mb} MB\n"
               + i18n.t("Caption language") + ": " + i18n.t(names.get(self.store.get("asr_lang") or "app", "")) +
               (f" ({lang})" if lang not in ("auto",) else "") + "\n\n"
               + i18n.t("It downloads once from huggingface.co; after that captions work offline. Download it now?"))
        box = QMessageBox(QMessageBox.Question, i18n.t("Download the speech model"), msg, parent=self)
        dl = box.addButton(i18n.t("Download") + f"  {mb} MB", QMessageBox.AcceptRole)
        box.addButton(i18n.t("Cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not dl:
            return

        def job(pr, cancel):
            TR.download_model(model, pr, cancel)

        def done():
            if TR.find_model(model) is not None:
                self.toast.say(i18n.t("Speech model ready"), "done")
                QTimer.singleShot(50, build)
        self.start("download", job, i18n.t("Downloading the speech model") + f" ({mb} MB)", then=done)

    def do_transcribe(self, after=None):
        if self.busy or not self.project.clusters:
            return
        paths = list(dict.fromkeys(c.take.path for c in self.project.clusters))

        def go(asr):
            def job(pr, cancel):
                for k, p in enumerate(paths):
                    self.transcripts[p] = asr(p, lambda v: pr((k + v) / len(paths)), cancel)
            self.start("transcribe", job, "TRANSCRIBING (LOCAL WHISPER)",
                       then=(lambda: (self.rebuild_transcript(), after())) if after else self.rebuild_transcript)
        self.with_speech_model(go)

    def do_deadair(self):
        if self.busy or not self.project.clusters:
            return
        paths = list(dict.fromkeys(c.take.path for c in self.project.clusters))

        def job(pr, cancel):
            for k, p in enumerate(paths):
                if p not in self.transcripts:
                    self.transcripts[p] = TR.Transcript(p, [])
                tr = self.transcripts[p]
                have = {(round(w.start, 2)) for w in tr.words if w.kind == "pause"}
                for a, b in TR.silence_spans(p):
                    if round(a, 2) not in have and b - a >= 0.6:
                        tr.words.append(TR.Word(f"[pause {b - a:.1f}s]", a + 0.125, b - 0.125, False, "pause"))
                tr.words.sort(key=lambda w: w.start)
                pr((k + 1) / len(paths))
        self.start("deadair", job, "FINDING DEAD AIR", then=self.rebuild_transcript)

    def do_purge(self):
        if self.busy or not self.transcripts:
            self.say("TRANSCRIBE OR FIND DEAD AIR FIRST")
            return
        self.push_undo()
        n_f = n_p = 0
        for tr in self.transcripts.values():
            n_f += tr.mark_fillers()
            n_p += tr.add_pauses() if not any(w.kind == "pause" for w in tr.words) else 0
            for w in tr.words:
                if w.kind == "pause":
                    w.deleted = True
        before = self.project.length
        TR.apply_deletions(self.project, self.transcripts)
        self.set_project(self.project)
        self.rebuild_transcript()
        self.say(f"PURGED {n_f} FILLERS + DEAD AIR - TIMELINE {before:.1f}S -> {self.project.length:.1f}S")

    def delete_words(self, keys):
        if self.busy or not keys:
            return
        self.push_undo()
        before = self.project.length
        for path, i in keys:
            self.transcripts[path].words[i].deleted = True
        TR.apply_deletions(self.project, self.transcripts)
        self.set_project(self.project)
        self.rebuild_transcript()
        self.say(f"CUT {len(keys)} WORDS - {before - self.project.length:.2f}S REMOVED")

    # ============================================================== manifest
    def project_meta(self):
        st = self.st or (next(iter(self.stabs.values())) if self.stabs else None)
        return dict(width=st.w if st else 1920, height=st.h if st else 1080, fps=st.fps if st else 30)

    def audio_notes(self):
        out = []
        for c in self.project.clusters:
            m = self.media.get(c.take.path)
            if m is not None and m["has_audio"] and not c.audio.mute:
                db = float(np.mean(m["audio"][m["audio"] > -80])) if (m["audio"] > -80).any() else -90
                out.append(f"{c.id}: average level {db:.0f} dBFS" + (" (quiet - consider +gain or normalize)" if db < -32 else ""))
            elif m is not None and not m["has_audio"]:
                out.append(f"{c.id}: source has no audio track")
        return out

    def open_manifest(self):
        self.set_context("manifest", 0)
        self.refresh_manifest()

    def refresh_manifest(self):
        if self.cl is not None:
            self.cl.settings = self.capture()
        notes = PC.notes(self.pacing, self.project_meta()["fps"]) if self.pacing else []
        self.manifest_p.edit.blockSignals(True)
        self.manifest_p.edit.setPlainText(MF.export(self.project, self.project_meta(), pacing_notes=notes, audio_notes=self.audio_notes()))
        self.manifest_p.edit.blockSignals(False)
        self._validate_manifest()

    def _manifest_text(self):
        t = self.manifest_p.edit.toPlainText()
        return t if "INSTRUCTIONS FOR AN AI ASSISTANT" in t else MF.GUIDE + t

    def copy_manifest(self):
        QApplication.clipboard().setText(self._manifest_text())
        self.say("COPIED - GUIDE INCLUDED. PASTE THE AI'S ANSWER BACK AND PRESS APPLY")

    def _validate_manifest(self):
        from .app import probe
        P, errs, warns, _ = MF.parse(self.manifest_p.edit.toPlainText(), probe, existing=self.project)
        self.manifest_p.set_status(errs, warns)

    def apply_manifest(self, text=None):
        from .app import probe
        if self.busy:
            return
        P, errs, warns, meta = MF.parse(text or self.manifest_p.edit.toPlainText(), probe, existing=self.project)
        self.manifest_p.set_status(errs, warns)
        if P is None:
            self.say("MANIFEST INVALID - NOTHING CHANGED")
            return False
        self.push_undo()
        self.set_project(P)
        self.say(f"MANIFEST APPLIED - {len(P.clusters)} CLIPS, {P.length:.1f}S" + (f", {len(warns)} WARNINGS" if warns else ""))
        return True

    def save_project(self, quiet=False):
        """Save to the project's own file; the first time (or with Save as), ask where. Returns True when saved."""
        cur = getattr(self, "project_file", "") or ""
        p = cur if (quiet and cur) else ""
        if not p:
            start = cur or os.path.join(os.path.dirname(self.project.clusters[0].take.path) if self.project.clusters else "",
                                        "project.steady.yaml")
            p, _ = QFileDialog.getSaveFileName(self, "Save project", start, "Steady project (*.yaml)")
        if not p:
            return False
        if self.cl is not None:
            self.cl.settings = self.capture()
        tmp = p + ".part"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(MF.export(self.project, self.project_meta(), pacing_notes=PC.notes(self.pacing) if self.pacing else []))
        os.replace(tmp, p)                                 # never a half-written project file
        self.project_file = p
        self.say("PROJECT SAVED")
        return True

    SESSION = os.path.join(os.path.expanduser("~"), ".steady", "session.steady.yaml")

    def autosave(self):
        """Before an update restart: keep the open project so the new version reopens it."""
        if not self.project.clusters or self.is_photo():
            return
        if self.cl is not None:
            self.cl.settings = self.capture()
        os.makedirs(os.path.dirname(self.SESSION), exist_ok=True)
        open(self.SESSION, "w", encoding="utf-8").write(MF.export(self.project, self.project_meta()))

    def restore_session(self, path=None):
        """After an update restart, a crash, or "Continue where you left off": reopen the project. Missing files can
        be located first (or Retry after reconnecting a drive). The backup is deleted only once the project is open
        again - if anything goes wrong it stays, and Retry tries again."""
        from . import recovery as R
        path = path or self.SESSION
        if not os.path.isfile(path):
            if path == self.SESSION:
                QTimer.singleShot(400, lambda: R.offer(self))
            return False
        retry = ("Retry", lambda: self.restore_session(path))
        try:
            t = open(path, encoding="utf-8").read()
        except OSError:
            return False
        if R.missing(t):
            t2 = R.RelinkDialog.run(self, t)
            if t2 is None:
                self.toast.say("Your project is kept. Open it again when its files are back.", "info", retry, ms=9000)
                self._home_resume() if hasattr(self, "_home_resume") else None
                return False
            t = t2
            try:                                          # keep the relinked copy, in case the reopen fails
                open(path, "w", encoding="utf-8").write(t)
            except OSError:
                pass
        from .app import probe
        try:
            P, errs, _w, _m = MF.parse(t, probe)
        except Exception:                                 # noqa
            P = None
        if P is None or not P.clusters:
            self.toast.say("Steady could not reopen the project. Its backup is kept.", "error", retry, ms=9000)
            return False
        R._state["restoring"] = True
        self.new_project(P.clusters[0].take.path)

        def later(n=0):                                   # once the first clip is analysed, rebuild the whole edit
            if self.busy and n < 240:
                QTimer.singleShot(500, lambda: later(n + 1))
                return
            ok = False
            try:
                ok = bool(self.apply_manifest(t)) and len(self.project.clusters) == len(P.clusters)
            except Exception:                             # noqa
                ok = False
            R._state["restoring"] = False
            if ok:
                R.discard(path)
                self.toast.say("Your project is back", "done")
            else:
                self.toast.say("Steady could not reopen the project. Its backup is kept.", "error", retry, ms=9000)
        QTimer.singleShot(800, later)
        return True

    def load_project(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open project", "", "Steady project (*.yaml *.yml)")
        if p:
            t = open(p, encoding="utf-8").read()
            self.manifest_p.edit.setPlainText(t)
            if self.apply_manifest(t):
                self.project_file = p

    # ============================================================= multiverse
    def open_multiverse(self):
        if self.busy or not self.project.clusters:
            return
        if self.cl is not None:
            self.cl.settings = self.capture()
        if self.mv is None:
            self.mv = Multiverse(self.project)
        self.mv.save(self.project)
        self._eng_st = self.st
        self.engine.configure(st=None)                    # the compare view renders on the UI thread: pause the live engine
        if self.mv_view is None:
            v = MultiverseView(STUDIO_INFO)
            v.setParent(self)
            v.fork.connect(self.mv_fork)
            v.switch.connect(self.mv_switch)
            v.mergeAll.connect(self.mv_merge_all)
            v.mergeRange.connect(self.mv_merge_range)
            v.close.connect(self.close_multiverse)
            v.timeChanged.connect(self.mv_compare)
            v.graph.picked.connect(lambda n: self.mv_compare())
            self.mv_view = v
        v = self.mv_view
        v.setGeometry(0, 76, self.width(), self.height() - 76)
        v.graph.set_mv(self.mv)
        v.set_length(self.project.length)
        self.mv_scores()
        v.show()
        v.raise_()
        self.mv_compare()

    def close_multiverse(self):
        if self.mv_view:
            self.mv_view.hide()
        self.engine.configure(st=self._eng_st)
        self.replan()

    def mv_scores(self):
        if not self.mv:
            return
        sc = {}
        for nid, nd in self.mv.nodes.items():
            if all(c.take.path in self.media for c in nd.project.clusters):
                sc[nid] = float(PC.project_pacing(nd.project, self.media)["score"].mean())
        self.mv_view.graph.score = sc

    def mv_fork(self):
        self.push_undo()
        self.mv.fork(self.project, f"branch {len(self.mv.nodes) + 1}")
        self.mv_view.graph.set_mv(self.mv)
        self.mv_view.set_length(self.project.length)
        self.mv_scores()
        self.mv_compare()
        self.say("FORKED - YOU ARE NOW EDITING THE NEW BRANCH")

    def mv_switch(self, nid):
        if nid and nid != self.mv.current:
            self.set_project(self.mv.switch(self.project, nid))
            self.mv_view.graph.set_mv(self.mv)
            self.mv_view.set_length(self.project.length)
            self.mv_compare()

    def mv_merge_all(self):
        src = self.mv_view.graph.sel
        if src and src != self.mv.current:
            self.push_undo()
            self.set_project(self.mv.merge_replace(self.project, src))
            self.mv_view.graph.set_mv(self.mv)
            self.mv_view.set_length(self.project.length)
            self.mv_compare()

    def mv_merge_range(self, t0, t1):
        src = self.mv_view.graph.sel
        if src and src != self.mv.current:
            self.push_undo()
            self.set_project(self.mv.merge_range(self.project, src, t0, t1))
            self.mv.save(self.project)
            self.mv_view.graph.set_mv(self.mv)
            self.mv_view.set_length(self.project.length)
            self.mv_scores()
            self.mv_compare()
            self.say(f"MERGED {t0:.1f}-{t1:.1f}S FROM THE OTHER BRANCH")

    def mv_compare(self, *_):
        if not self.mv_view or not self.mv_view.isVisible():
            return
        t = self.mv_view.time()
        sel = self.mv_view.graph.sel
        self.mv.save(self.project)
        for view, nid in ((self.mv_view.va, self.mv.current), (self.mv_view.vb, sel)):
            if nid is None:
                continue
            img, note = self.compare_frame(self.mv.nodes[nid].project, t)
            view.set_frame(img, note)
        self.mv_view.va.label = f"A  -  {i18n.t('ACTIVE')}: {self.mv.nodes[self.mv.current].name}"
        self.mv_view.vb.label = f"B  -  {self.mv.nodes[sel].name if sel else 'SELECT A BRANCH'}"

    def compare_frame(self, proj, t, width=520):
        """One preview frame of any project at time t (used by the side-by-side compare)."""
        from . import app as A
        from .core import FrameSource
        ci, off = proj.locate(min(t, max(0.0, proj.length - 0.01)))
        if ci is None:
            return None, "EMPTY"
        c = proj.clusters[ci]
        st = self.stabs.get(c.take.path)
        if st is None or st.motion is None:
            return None, "OPEN THIS CLIP FIRST (NOT ANALYSED)"
        try:
            d = dict(A.DEFAULT, **(c.settings or {}))
            plan = A.plan_from_settings(st, dict(d, fr_on=False, look_path=""), None)
            fs = self._cfs.get(st.path)
            if fs is None:
                import cv2
                cap = cv2.VideoCapture(st.read_path)
                sw = cap.get(3) or st.w
                cap.release()
                fs = self._cfs[st.path] = FrameSource(st.read_path, min(1.0, width / sw), cap=8)
            i = int(round(c.take.in_s * st.fps)) + int(off * st.fps)
            return st.render(min(i, st.n - 1), fs, plan), ""
        except Exception:
            log(traceback.format_exc())
            return None, "RENDER ERROR"

    # =========================================================== gyro / AI fill / tune
    def load_gyro(self, from_video):
        if self.busy or not self.ready():
            return
        path = None
        if not from_video:
            path, _ = QFileDialog.getOpenFileName(self, "Gyro log", "", "Gyro data (*.gcsv *.csv *.txt *.mp4 *.mov)")
            if not path:
                return
        st = self.st
        box = {}

        def job(pr, cancel):
            box["r"] = st.load_gyro(path)

        def done():
            r = box["r"]
            self.gyro_stat.setText(f"CALIBRATED  OFFSET {r['offset'] * 1000:+.0f} MS   FOCAL {r['f_px']:.0f} PX   FIT {r['score'] / 3:.2f}   {r['samples']} SAMPLES")
            self.gyro_on.setChecked(True)
            self.say("GYRO LOADED AND CALIBRATED")
        self.start("gyro", job, "CALIBRATING GYRO", then=done)

    def _ai_fill_toggled(self, on):
        if on and self.edges.index() != 2:
            self.edges.setIndex(2, emit=True)
        self.touch()

    def get_fill_model(self):
        if self.busy:
            return
        self.start("model", lambda pr, c: neural_fill.download(pr, c), "DOWNLOADING AI FILL MODEL", then=self._model_ui)

    def autotune(self, show=True):
        if not self.ready() or self.busy:
            return
        from . import autotune as AT
        r = AT.recommend(self.st)
        self._loading = True
        self.sm.setValue(r["smooth"], emit=False)
        self.smooth_label(r["smooth"])
        self.edges.setIndex(r["edges"])
        self.level.setChecked(r["level"])
        self.rs.setChecked(r["rs"])
        self.rsa.setEnabled(r["rs"])
        self.mz.setValue(r["mz"], emit=False)
        self.mzv.setText(str(r["mz"]))
        self._loading = False
        self.touch()
        self.say("AUTO-TUNED: " + r["reasons"][1][:60])
        if show:
            QMessageBox.information(self, "Auto-tune", "\n".join(r["reasons"]))
        return r

    # ================================================================ clip panel
    def _clip_changed(self, *_):
        if self._loading or self.cl is None:
            return
        c = self.cl
        c.transition = dict(type=TRANS_TYPES[self.trans_seg.currentIndex()], dur=self.trans_dur.value() / 10)
        from .core import CLIP_ANIMS
        c.anim = CLIP_ANIMS[self.anim_seg.currentIndex()]
        self.move_w.setVisible(c.anim == "move")
        self.trans_lbl.setText(f"{self.trans_dur.value() / 10:.1f} s")
        self._trans_vis(c.transition["type"])
        self.replan()

    def _move_box(self):
        """Custom move: the picture's zoom and centre at the start and at the end of the clip; Steady glides between."""
        from PySide6.QtWidgets import QGridLayout
        self.move_w = QWidget()
        g = QGridLayout(self.move_w)
        g.setContentsMargins(0, 4, 0, 0)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        self.move_sl = {}
        for col, (end, title) in enumerate((("0", "Start"), ("1", "End"))):
            cap = QLabel(i18n.t(title))
            cap.setObjectName("cap")
            g.addWidget(cap, 0, col * 2, 1, 2)
            for row, (k, lab, lo, hi, dv) in enumerate((("z", "Zoom", 100, 250, 100 if end == "0" else 125),
                                                        ("x", "Left / right", -50, 50, 0), ("y", "Up / down", -50, 50, 0)), 1):
                lb = QLabel(i18n.t(lab))
                lb.setObjectName("muted")
                s = TickSlider(lo, hi, dv, height=24)
                s.valueChanged.connect(lambda v, kk=k + end: self._move_changed(kk, v))
                g.addWidget(lb, row, col * 2)
                g.addWidget(s, row, col * 2 + 1)
                self.move_sl[k + end] = s
        self.move_w.hide()
        return self.move_w

    def _move_changed(self, key, v):
        if self._loading or self.cl is None:
            return
        self.cl.move[key] = int(v)
        self.replan()

    def _trans_vis(self, t):
        """A cut has no length: hide the duration slider and its readout for it."""
        cut = (t == "cut")
        self.trans_dur.setVisible(not cut)
        self.trans_lbl.setVisible(not cut)

    def _speed_ui(self):
        from . import speed as SP
        c = self.cl
        sp, rp = getattr(c, "speed", 1.0), getattr(c, "ramp", "none")
        near = min(range(len(SP.SPEEDS)), key=lambda k: abs(SP.SPEEDS[k] - sp))
        self.speed_seg.setIndex(near, emit=False)
        for k, b in self.ramp_btns.items():
            b.setChecked(k == rp)
        self.ramp_curve.set(rp, sp)
        self.speed_lbl.setText(f"{sp:.2g}x" + ("" if rp == "none" else "  ·  " + i18n.t(SP.RAMPS[rp][0])))

    def _retime(self, speed=None, ramp=None):
        """Change a clip's speed/ramp: the same piece of source, a new length on the timeline."""
        from . import speed as SP
        c, st = self.cl, self.st
        if c is None or st is None or self.busy or self.is_photo():
            return
        sp0, rp0 = getattr(c, "speed", 1.0), getattr(c, "ramp", "none")
        sp1, rp1 = (sp0 if speed is None else speed), (rp0 if ramp is None else ramp)
        if (sp1, rp1) == (sp0, rp0):
            return
        self.push_undo()
        src = SP.src_length(c.length, sp0, rp0)
        avail = max(0.1, st.n / st.fps - c.take.in_s)
        c.speed, c.ramp = sp1, rp1
        c.length = max(0.2, min(SP.out_length(min(src, avail), sp1, rp1), 600.0))
        self.project.retime()
        self.refresh_range(0)
        self.replan()
        self.tlw.update()
        self.update_stats()
        self._speed_ui()
        self.say(f"SPEED {sp1:g}X" + ("" if rp1 == "none" else "  " + SP.RAMPS[rp1][0]))

    def _speed_changed(self, *_):
        if self._loading:
            return
        from . import speed as SP
        self._retime(speed=SP.SPEEDS[self.speed_seg.index()])

    def _ramp_picked(self, k):
        if self._loading:
            return
        self._retime(ramp=k)
        self._speed_ui()

    def _studio_enter(self):
        c = self.cl
        self._loading = True
        t = c.transition.get("type", "cut")
        self.trans_seg.setCurrentIndex(TRANS_TYPES.index(t) if t in TRANS_TYPES else 0)
        self.trans_dur.setValue(int(round(c.transition.get("dur", 0.5) * 10)), emit=False)
        self.trans_lbl.setText(f"{c.transition.get('dur', 0.5):.1f} s")
        self._trans_vis(t)
        from .core import CLIP_ANIMS
        self.anim_seg.setCurrentIndex(CLIP_ANIMS.index(c.anim) if c.anim in CLIP_ANIMS else 0)
        self.move_w.setVisible(c.anim == "move")
        for k, s in self.move_sl.items():
            s.setValue(int(c.move.get(k, s.value())), emit=False)
        self._speed_ui()
        self.gyro_on.setChecked(bool((c.settings or {}).get("gyro", False)) and self.st.gyro is not None)
        self.gyro_stat.setText("CALIBRATED" if self.st.gyro is not None else "NO GYRO LOADED")
        self.ai_fill.setChecked(bool((c.settings or {}).get("ai_fill", False)))
        self._loading = False
