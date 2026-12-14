"""What's new: a small card shown once after Steady is installed or updated to a new version (and from the More menu)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import __version__, channel, i18n, version_number
from . import theme as T
from .icons import icon

NOTES = [
    ("layers", "Effects as layers", "Tap a preview tile to add an effect. Stack effects as layers: "
                                                "reorder, hide, duplicate, time them on the clip, keyframe any setting, "
                                                "or put them only on the person or the background. Plus 20 new effects: "
                                                "strobe, super zoom, ASCII, pixel sort, oil paint, cartoon and more."),
    ("sliders-horizontal", "Every effect is adjustable", "Press EDIT on any effect: position, size, angle, colour, speed "
                                                        "and tempo - and choose where it shows, or drag it on the picture."),
    ("sun", "Effects rebuilt, and 13 new", "Halation, bloom, mist, light rays and flares now glow like real film and "
                                           "glass. New: RGB split, zoom hit, motion and spin blur, echo, liquid warp, light "
                                           "sweep, lens blur, lens warp, cinematic focus, vignette, camera looks and ribbed glass."),
    ("wand-sparkles", "Creative effects", "Collage, pixel art, colour splash, highlights only and mirror - for videos "
                                          "and photos."),
    ("layers", "Textures", "Liquid marble, coloured noise, light streaks, glitter, halftone, glitches, film burn, paper, "
                           "prism and scan lines - all made here, nothing to download."),
    ("audio-lines", "Effects on the beat", "Zoom pulse, beat flash, zoom hit, RGB split and glitch hit every beat - set "
                                           "the tempo of your song."),
    ("captions", "Big word captions", "The key word big in a bright gradient, the others small around it - in Arabic too. "
                                      "Plus two new text styles: Purple pop and Lime pop."),
    ("list-checks", "Simple is now step by step", "Six guided steps: Open, Fix, Style, Text, Music, Export. Pro keeps the "
                                                "full editor with every tool."),
    ("square-dashed", "Green screen and picture in picture", "Clean hair and edges and no green glow on people. Put a face "
                                                             "cam, a product or a screen in a corner."),
    ("audio-waveform", "Remove silences, record a voice-over", "Jump cuts in one click, and talk over your video from the "
                                                              "playhead. No download."),
    ("briefcase-business", "Max: more for client work", "Several brand kits, an export queue, subtitle files, handover "
                                                        "packs, client notes and thumbnails - free for a limited time."),
    ("layout-grid", "Templates, music and animated captions", "16 ready-made looks, Steady's own music free to use anywhere, "
                                                            "and captions where the spoken word lights up - in Arabic too."),
    ("log-out", "Back, and Save and quit", "Back takes you Home with your edit kept. Save and quit saves and closes in one click."),
    ("user-round-x", "Remove the background of a video", "Blur it, make it one colour or put a picture behind - on this computer."),
    ("shield-check", "Your work is kept safe", "A copy of your project is saved every 45 seconds while you edit."),
]


class WhatsNew(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from .widgets import pop_in
        pop_in(self)
        self.setWindowTitle(i18n.t("What's new"))
        self.setMinimumWidth(540)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 26, 28, 22)
        v.setSpacing(16)
        top = QHBoxLayout()
        from .dots import DotHeading
        self.head = DotHeading("Steady " + version_number(), cell=3.2)
        top.addWidget(self.head, 1)
        if "-" in __version__:
            pill = QLabel(i18n.t(channel() or "Beta"))
            pill.setStyleSheet(f"color: {T.GREEN}; border: 1px solid {T.GREEN_DIM}; border-radius: 9px; "
                               f"padding: 2px 10px; font-size: 12px; font-weight: 600; background: {T.SEL};")
            top.addWidget(pill, 0, Qt.AlignVCenter)
        v.addLayout(top)
        for ic, title, sub in NOTES:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(14)
            disc = QLabel()
            disc.setFixedSize(36, 36)
            disc.setAlignment(Qt.AlignCenter)
            disc.setStyleSheet(f"background: {T.PANEL2}; border-radius: 10px;")
            disc.setPixmap(icon(ic, T.GREEN, 18).pixmap(18, 18))
            h.addWidget(disc, 0, Qt.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(2)
            a = QLabel(i18n.t(title))
            a.setStyleSheet("font-size: 14px; font-weight: 600;")
            b = QLabel(i18n.t(sub))
            b.setObjectName("muted")
            b.setWordWrap(True)
            col.addWidget(a)
            col.addWidget(b)
            h.addLayout(col, 1)
            v.addWidget(row)
        bot = QHBoxLayout()
        bot.addStretch(1)
        ok = QPushButton(i18n.t("Start editing"))
        ok.setObjectName("primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        bot.addWidget(ok)
        v.addLayout(bot)

    def showEvent(self, e):
        super().showEvent(e)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(120, self.head.reveal)


def maybe_show(win, fresh=False):
    """Once per new version (not on the very first start - the setup wizard is the welcome there)."""
    st = win.store
    if st.get("seen_version") == __version__:
        return
    st.set("seen_version", __version__)
    if not fresh:
        WhatsNew(win).exec()
