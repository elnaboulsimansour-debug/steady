"""What the AI page's cards do (mixed into the main window). Every card calls the tool that already exists in
Steady - this file only decides the order of the clicks a person would otherwise make themselves."""
import os

from PySide6.QtWidgets import QMessageBox

from . import i18n

VIDEO_CARDS = [
    ("Only in Steady", [
        ("ghost", "scissors", "Cut the ums and pauses", "Finds filler words and silences in the speech and cuts them out", True),
        ("pacing", "pulse", "Find the boring parts", "Marks the timeline where viewers are likely to lose interest", True),
        ("vibe", "palette", "Copy a photo's look", "Copies the colour and light of any photo onto your clip, skin kept natural", True),
        ("formats", "ratio", "Every format at once", "9:16, 1:1 and 16:9 versions that keep following the action", True),
        ("branch", "branch", "Try another version", "Branch the edit, change anything, compare, keep the best", True),
        ("astext", "doc", "Edit with any AI chat", "Your whole edit as text: paste it into a chatbot, paste the answer back", True),
        ("autotune", "gauge", "Measure the shake", "Reads how shaky the clip is and sets the smoothness for you", True),
    ]),
    ("Studio tools", [
        ("silence", "audio-waveform", "Remove silences", "Cuts every quiet gap out of the whole edit - jump cuts in one click, no download", False),
        ("greenscreen", "square-dashed", "Green screen", "Takes out a green or blue screen with clean hair and edges", False),
        ("pip", "picture-in-picture-2", "Picture in picture", "A face cam, product or screen in a box over the clip", False),
        ("voiceover", "mic", "Record a voice-over", "Talk over the video from the playhead; the take lands on the timeline", False),
    ]),
    ("AI tools", [
        ("bg_video", "user-round-x", "Remove the background", "Keeps the people and things in front - blur, colour or a picture behind", False),
        ("captions", "captions", "Auto captions", "Turns the speech into timed captions on your video", False),
        ("voice", "mic-vocal", "Clean up the voice", "Takes wind, traffic and room noise out of speech", False),
        ("subject", "target", "Follow the subject", "Keeps a person or object steady where you want it in the frame", False),
        ("fill", "sparkle", "Rebuild the edges", "Fills the borders that stabilizing leaves, instead of zooming in", False),
        ("upscale", "upscale", "Upscale 2x", "Bigger, sharper video from small or old footage", False),
    ]),
]

PHOTO_CARDS = [
    ("AI tools", [
        ("cutout", "image-minus", "Cut out the background", "Saves the subject as a PNG with a see-through background", False),
        ("portrait", "person-standing", "Blur the background", "Click the subject - the background goes soft like a big lens", False),
        ("remove", "eraser", "Remove an object", "Click something you don't want - it disappears and the gap is filled", False),
        ("select", "target", "Select the subject", "Click an object and Steady masks exactly it", False),
        ("autolight", "sparkle", "Auto light", "Balances exposure, contrast and colour for this photo", False),
        ("upscale_photo", "upscale", "Upscale 2x", "A bigger, sharper copy of a small photo", False),
    ]),
]


# Simple mode shows fewer cards: the everyday ones. Pro shows them all. (Nothing is removed - switch to Pro.)
SIMPLE_CARDS = {"ghost", "vibe", "formats", "bg_video", "captions", "voice", "silence", "greenscreen", "voiceover",
                "cutout", "portrait", "remove", "autolight"}


ADVANCED_CARDS = {"branch", "astext"}       # tools for power users: shown only with Settings > Advanced tools


def cards_for(photo, simple, advanced=False):
    groups = PHOTO_CARDS if photo else VIDEO_CARDS
    if not advanced:
        groups = [(h, [c for c in items if c[0] not in ADVANCED_CARDS]) for h, items in groups]
    if not simple:
        return groups
    out = [(h, [c for c in items if c[0] in SIMPLE_CARDS]) for h, items in groups]
    return [(h, items) for h, items in out if items]


class AIMixin:
    def _ai_init(self):
        from .ai_hub import AIPanel
        self.ai_p = AIPanel()
        self.ai_p.picked.connect(self.ai_pick)
        self.ai_p.bgChanged.connect(self.ai_bg_changed)
        self.ix_ai = self.morph.add(self.ai_p)

    # ------------------------------------------------------------------ page
    def ai_open(self):
        if self.cl is None:
            return
        photo = self.is_photo()
        simple = getattr(self, "mode", "simple") not in ("pro", "max")
        adv = bool(self.store.get("adv_tools"))
        self.ai_p.set_cards(("photo" if photo else "video") + ("-simple" if simple else "") + ("-adv" if adv else ""),
                            cards_for(photo, simple, adv))
        self.set_context("ai", self.cur)
        if hasattr(self, "rail"):
            self.rail.select("ai")
        self.ai_refresh()
        self.ai_p.reveal()

    def ai_refresh(self):
        c = self.ai_p.cards
        if not c or self.cl is None:
            return
        from . import bgremove as BG
        if "bg_video" in c:
            from . import video_bg as VB
            bg = (self.cl.settings or {}).get("bg") or {}
            ready = self.st is not None and VB.have(self.st.path)
            on = ready and bg.get("mode", "off") != "off"
            c["bg_video"].set_state("On" if on else ("Ready" if ready else ("" if BG.available() else i18n.t("{} MB once").replace("{}", "178"))), on)
            box = self.ai_p.bg_box
            if box is not None:
                box.setVisible(ready)
                if ready:
                    box.set_value(bg if bg else dict(mode="off"))
        if "cutout" in c:
            c["cutout"].set_state("" if BG.available() else i18n.t("{} MB once").replace("{}", "178"))
        if "greenscreen" in c:
            on = bool(((self.cl.settings or {}).get("chroma") or {}).get("on"))
            c["greenscreen"].set_state("On" if on else "", on)
        if "pip" in c:
            on = bool(((self.cl.settings or {}).get("pip") or {}).get("on"))
            c["pip"].set_state("On" if on else "", on)
        if "pacing" in c:
            c["pacing"].set_state("On" if self.b_pace.isChecked() else "", self.b_pace.isChecked())
        if "vibe" in c:
            on = bool(getattr(self, "look_path", ""))
            c["vibe"].set_state("On" if on else "", on)
        if "formats" in c:
            c["formats"].set_state("On" if self.fr_on.isChecked() else "", self.fr_on.isChecked())
        if "autotune" in c:
            on = self.stab_on.isChecked()
            c["autotune"].set_state("On" if on else "", on)
        if "fill" in c:
            on = self.stab_on.isChecked() and self.edges.index() == 2
            c["fill"].set_state("On" if on else "", on)
        if "subject" in c:
            on = self.st is not None and self.st.subj is not None
            c["subject"].set_state("On" if on else "", on)
        if "upscale" in c:
            on = self.up.index() > 0
            c["upscale"].set_state(["", "1.5x", "2x"][self.up.index()], on)
        if "captions" in c:
            n = sum(1 for t in self.project.texts if getattr(t, "style", "") == "caption" or getattr(t, "caption", False))
            c["captions"].set_state(f"{n}" if n else "", bool(n))
        if "ghost" in c or "captions" in c:
            try:
                from . import transcript as TR
                model, _lang = self._asr_plan()
                need = TR.find_model(model) is None
                mb = TR.MODEL_MB.get(model, 0)
            except Exception:                       # noqa
                need, mb = False, 0
            for k in ("ghost", "captions"):
                if k in c and not c[k].on and need and mb:
                    c[k].set_state(i18n.t("{} MB once").replace("{}", str(mb)))

    # ------------------------------------------------------------------ cards
    def ai_pick(self, key):
        if self.busy:
            self.toast.say(i18n.t("Wait for the current job to finish"), "info")
            return
        fn = getattr(self, "_ai_" + key, None)
        if fn is not None:
            fn()
        self.ai_refresh()

    # video
    def _ai_silence(self):
        from .silence_sheet import SilenceSheet
        SilenceSheet(self).exec()

    def _ai_greenscreen(self):
        from .keying_sheet import GreenScreenSheet
        self._open_tool(GreenScreenSheet)

    def _ai_pip(self):
        from .keying_sheet import PipSheet
        self._open_tool(PipSheet)

    def _ai_voiceover(self):
        from .voiceover import VoiceOverSheet
        self._open_tool(VoiceOverSheet)

    def _open_tool(self, cls):
        """Non-modal tool windows stay beside the preview; one of each at a time."""
        old = getattr(self, "_tool_win", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:
                pass
        self._tool_win = cls(self)
        self._tool_win.show()

    def _ai_ghost(self):
        paths = {c.take.path for c in self.project.clusters}
        if paths and all(p in self.transcripts for p in paths):
            self.do_purge()
            self.open_transcript()
            return
        self.do_transcribe(after=lambda: (self.do_purge(), self.open_transcript()))

    def _ai_pacing(self):
        self.b_pace.setChecked(not self.b_pace.isChecked())

    def _ai_vibe(self):
        self.rail_picked("vibe")
        if not getattr(self, "look_path", ""):
            self.upload_ref()

    def _ai_formats(self):
        if not self.fr_on.isChecked():
            self.fr_on.setChecked(True)
        self.rail_picked("frame")

    def _ai_branch(self):
        self.open_multiverse()

    def _ai_astext(self):
        self.open_manifest()

    def _ai_autotune(self):
        if not self.stab_on.isChecked():
            self.stab_on.setChecked(True)
        self.autotune()
        self.rail_picked("stabilize")

    def _ai_fill(self):
        if not self.stab_on.isChecked():
            self.stab_on.setChecked(True)
        self.edges.setIndex(2)
        self.edges_changed(2)
        self.rail_picked("stabilize")

    def _ai_subject(self):
        self.rail_picked("subject")

    def _ai_upscale(self):
        self.up.setIndex(2)
        self.upscale_changed()
        self.rail_picked("output")

    def _ai_captions(self):
        self.make_captions()

    def _ai_voice(self):
        if self.st is None:
            return
        studio = self.audio_studio
        self.show_audio_studio(self.st.path, for_clip=self.cur,
                               then=lambda ok: ok and studio.apply("ai_voice"))

    def _ai_bg_video(self):
        """Remove the background: the model once (178 MB), then the clip's mattes once, then it is a switch."""
        from . import bgremove as BG
        from . import video_bg as VB
        if self.st is None or self.cl is None or self.is_photo():
            return
        if not BG.available():
            if QMessageBox.question(self, i18n.t("Remove the background"),
                                    i18n.t("The background remover is a one-time download of about 178 MB. "
                                           "After that it works offline. Download it now?")) != QMessageBox.Yes:
                return
            self.start("download", lambda pr, cancel: BG.download(pr, cancel),
                       i18n.t("Downloading the background remover"), then=self._ai_bg_video)
            return
        st = self.st
        if VB.have(st.path):
            bg = dict((self.cl.settings or {}).get("bg") or {})
            bg["mode"] = "off" if bg.get("mode", "off") != "off" else (bg.get("last") or "blur")
            self.ai_bg_changed(dict(bg))
            return
        read = st.read_path

        def job(pr, cancel):
            VB.analyze(st.path, pr, cancel, n_hint=st.n, read=read)

        def done():
            if VB.have(st.path):
                self.ai_bg_changed(dict(mode="blur", amount=70, colour="#00b140", image=""))
                self.toast.say(i18n.t("Background found in every frame - pick what goes behind"), "done")
        self.start("export", job, i18n.t("Finding the background in every frame"), then=done)

    def ai_bg_changed(self, d):
        if self.cl is None:
            return
        d = dict(d)
        if d.get("mode", "off") != "off":
            d["last"] = d["mode"]
        else:
            d["last"] = ((self.cl.settings or {}).get("bg") or {}).get("last", "blur")
        self.cl.settings = dict(self.cl.settings or {}, bg=d)
        self.replan()
        self.ai_refresh()

    # photo
    def _ai_cutout(self):
        self.photo_cutout()

    def _photo_tool_tab(self, tab, btn):
        from .photo_panel import TABS
        self.tlw.select("video", self.cur)
        self.set_context("video", self.cur)
        self.photo_p.show_tab(TABS.index(tab))
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        if hasattr(self, "rail"):
            self.rail.select("ai")

    def _ai_portrait(self):
        self._photo_tool_tab("FX", self.photo_p.b_portrait)
        self.say(i18n.t("Click the subject in the photo"))

    def _ai_remove(self):
        self._photo_tool_tab("RETOUCH", self.photo_p.b_remove)
        self.say(i18n.t("Click what you want to remove"))

    def _ai_select(self):
        self._photo_tool_tab("LOCAL", self.photo_p.b_select)
        self.say(i18n.t("Click the object to select it"))

    def _ai_autolight(self):
        self.photo_p.autoTone.emit()

    def _ai_upscale_photo(self):
        """A 2x copy of the developed photo, with the same AI upscaler the video export uses."""
        if self.cl is None or not self.is_photo():
            return
        from PySide6.QtWidgets import QFileDialog
        try:
            from PIL import Image
            with Image.open(self.cl.take.photo) as im:
                big_side = max(im.size)
        except Exception:                                   # noqa
            big_side = 0
        if big_side > 2400:
            self.toast.say(i18n.t("This photo is already large - upscaling is for small photos (up to 2400 px)"), "info")
            return
        self.cl.settings = self.capture()
        src, d = self.cl.take.photo, dict(self.cl.settings)
        stem = os.path.splitext(os.path.basename(src))[0]
        out, _ = QFileDialog.getSaveFileName(self, i18n.t("Save the bigger copy"),
                                             os.path.join(self.store.get("out_dir") or os.path.dirname(src),
                                                          stem + "_2x.png"), "PNG (*.png);;JPEG (*.jpg)")
        if not out:
            return
        texts = list(self.project.texts)

        def job(pr, cancel):
            import cv2
            from .stills import render_photo
            from .upscale import Upscaler
            pr(0.05)
            img = render_photo(src, d, texts, 0.0, None)
            up = Upscaler(2.0, self.store.get("ai_engine") or "photo")
            pr(0.2)
            big = up(img)
            pr(0.95)
            ok, buf = cv2.imencode(os.path.splitext(out)[1] or ".png", big)
            if not ok:
                raise RuntimeError("encode")
            buf.tofile(out)
        self.start("export", job, i18n.t("Making a bigger copy"),
                   then=lambda: self.toast.say(i18n.t("Saved") + "  " + os.path.basename(out), "done"))
